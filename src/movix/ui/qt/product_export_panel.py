from __future__ import annotations

from types import MappingProxyType

try:
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QPushButton
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import CommandId
from movix.app._canvas_session import (
    _CanvasPreset,
    _CanvasSessionSnapshot,
    _CanvasSessionState,
)
from movix.export import ExportReceipt, ExportState

from ._product_export import (
    _CommandExportAdapter,
    _ProductExportObservation,
)
from .command_actions import _QtCommandActionRegistry
from .command_dispatch import _QtCommandDispatchBridge
from .export_panel import ExportPanel


_CANVAS_ROW_PRESETS = MappingProxyType(
    {
        1: _CanvasPreset.LANDSCAPE,
        2: _CanvasPreset.PORTRAIT,
    }
)
_CANVAS_PRESET_ROWS = MappingProxyType(
    {
        _CanvasPreset.LANDSCAPE: 1,
        _CanvasPreset.PORTRAIT: 2,
    }
)
_CANVAS_LABELS = MappingProxyType(
    {
        _CanvasPreset.LANDSCAPE: "横屏",
        _CanvasPreset.PORTRAIT: "竖屏",
    }
)
_BUTTON_COMMANDS = (
    CommandId.EXPORT_START,
    CommandId.EXPORT_CANCEL,
    CommandId.EXPORT_RETRY,
    CommandId.EXPORT_OPEN_OUTPUT,
)


class _QtProductExportPanelAdapter:
    """Passive, session-bound product adapter for one existing ExportPanel."""

    __slots__ = (
        "_session_id",
        "_project_id",
        "_timeline_id",
        "_command_adapter",
        "_canvas_state",
        "_panel",
        "_registry",
        "_bridge",
        "_buttons",
        "_actions",
        "_button_slots",
        "_action_slots",
        "_canvas_slot",
        "_closed",
        "__weakref__",
    )

    def __init__(
        self,
        *,
        session_id: str,
        project_id: str,
        timeline_id: str,
        command_adapter: _CommandExportAdapter,
        canvas_state: _CanvasSessionState,
        panel: ExportPanel,
        registry: _QtCommandActionRegistry,
        bridge: _QtCommandDispatchBridge,
    ) -> None:
        _validate_identity(session_id, "session_id")
        _validate_identity(project_id, "project_id")
        _validate_identity(timeline_id, "timeline_id")
        if type(command_adapter) is not _CommandExportAdapter:
            raise TypeError("command_adapter must be a _CommandExportAdapter")
        if not isinstance(canvas_state, _CanvasSessionState):
            raise TypeError("canvas_state must be a _CanvasSessionState")
        if not isinstance(panel, ExportPanel):
            raise TypeError("panel must be an ExportPanel")
        if not isinstance(registry, _QtCommandActionRegistry):
            raise TypeError("registry must be a _QtCommandActionRegistry")
        if not isinstance(bridge, _QtCommandDispatchBridge):
            raise TypeError("bridge must be a _QtCommandDispatchBridge")
        if bridge._registry is not registry:
            raise ValueError("bridge and product adapter must share the same registry")

        panel._product_assert_bindable()
        buttons = panel._product_command_buttons()
        if len(buttons) != len(_BUTTON_COMMANDS) or any(
            not isinstance(button, QPushButton) for button in buttons
        ):
            raise TypeError("ExportPanel must provide four QPushButton command controls")
        actions = tuple(registry.action_for(command_id) for command_id in _BUTTON_COMMANDS)
        if any(not isinstance(action, QAction) for action in actions):
            raise TypeError("registry must provide QAction command objects")

        observation = command_adapter._observe_product(
            session_id=session_id,
            project_id=project_id,
            timeline_id=timeline_id,
            canvas_state=canvas_state,
        )
        projection = _projection_values(
            observation,
            session_id=session_id,
            project_id=project_id,
            timeline_id=timeline_id,
        )

        self._session_id = session_id
        self._project_id = project_id
        self._timeline_id = timeline_id
        self._command_adapter = command_adapter
        self._canvas_state = canvas_state
        self._panel = panel
        self._registry = registry
        self._bridge = bridge
        self._buttons = buttons
        self._actions = actions
        self._button_slots: tuple[object, ...] = ()
        self._action_slots: tuple[object, ...] = ()
        self._canvas_slot = self._on_canvas_activated
        self._closed = False

        panel._product_bind(self)
        try:
            panel._product_connect_canvas_activated(self, self._canvas_slot)
            button_slots: list[object] = []
            action_slots: list[object] = []
            for button, action in zip(buttons, actions):
                def button_slot(
                    _checked: bool = False,
                    *,
                    command_action: QAction = action,
                ) -> None:
                    if not self._closed:
                        command_action.trigger()

                def action_slot(
                    *,
                    command_button: QPushButton = button,
                    command_action: QAction = action,
                ) -> None:
                    if not self._closed:
                        _project_action(command_action, command_button)

                button.clicked.connect(button_slot)
                button_slots.append(button_slot)
                self._button_slots = tuple(button_slots)
                action.changed.connect(action_slot)
                action_slots.append(action_slot)
                self._action_slots = tuple(action_slots)
            for button, action in zip(buttons, actions):
                _project_action(action, button)
            self._apply_projection(*projection)
        except Exception:
            self._disconnect_adapter_connections()
            panel._product_release(self)
            self._closed = True
            raise

    @property
    def is_closed(self) -> bool:
        return self._closed

    def refresh(self) -> None:
        self._ensure_open()
        observation = self._command_adapter._observe_product(
            session_id=self._session_id,
            project_id=self._project_id,
            timeline_id=self._timeline_id,
            canvas_state=self._canvas_state,
        )
        projection = _projection_values(
            observation,
            session_id=self._session_id,
            project_id=self._project_id,
            timeline_id=self._timeline_id,
        )
        self._apply_projection(*projection)

    def select_canvas_row(self, row: int) -> None:
        self._ensure_open()
        owner = _observe_canvas(self._canvas_state, session_id=self._session_id)
        self._panel._product_set_canvas_row(self, _row_for_canvas(owner.selected_preset))
        try:
            _validate_canvas_row(row)
            if row == 0:
                return
            preset = _CANVAS_ROW_PRESETS[row]
            committed = self._canvas_state.select(
                session_id=self._session_id,
                preset=preset,
            )
            committed = _require_committed_canvas(
                committed,
                session_id=self._session_id,
                preset=preset,
            )
            self._panel._product_set_canvas_row(
                self,
                _row_for_canvas(committed.selected_preset),
            )
        except Exception:
            self._restore_current_canvas()
            raise

        try:
            self._bridge.refresh()
        except Exception:
            self._restore_current_canvas()
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._disconnect_adapter_connections()
        self._panel._product_release(self)

    def _on_canvas_activated(self, row: object) -> None:
        if self._closed:
            return
        self.select_canvas_row(row)  # type: ignore[arg-type]

    def _apply_projection(
        self,
        state: ExportState,
        current_canvas_row: int,
        job_canvas_text: str,
        receipt_output_size_bytes: int | None,
    ) -> None:
        self._panel._product_project_task(
            self,
            state=state,
            current_canvas_row=current_canvas_row,
            job_canvas_text=job_canvas_text,
            receipt_output_size_bytes=receipt_output_size_bytes,
        )

    def _restore_current_canvas(self) -> None:
        try:
            owner = _observe_canvas(self._canvas_state, session_id=self._session_id)
            self._panel._product_set_canvas_row(
                self,
                _row_for_canvas(owner.selected_preset),
            )
        except Exception:
            pass

    def _disconnect_adapter_connections(self) -> None:
        try:
            self._panel._product_disconnect_canvas_activated(
                self,
                self._canvas_slot,
            )
        except (RuntimeError, TypeError):
            pass
        for button, slot in zip(self._buttons, self._button_slots):
            _disconnect_signal(button.clicked, slot)
        for action, slot in zip(self._actions, self._action_slots):
            _disconnect_signal(action.changed, slot)

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("_QtProductExportPanelAdapter is closed")


def _projection_values(
    observation: object,
    *,
    session_id: str,
    project_id: str,
    timeline_id: str,
) -> tuple[ExportState, int, str, int | None]:
    if type(observation) is not _ProductExportObservation:
        raise TypeError("product observation must be a _ProductExportObservation")
    if observation.session_id != session_id:
        raise ValueError("product observation session_id does not match adapter")
    if observation.project_id != project_id:
        raise ValueError("product observation project_id does not match adapter")
    if observation.timeline_id != timeline_id:
        raise ValueError("product observation timeline_id does not match adapter")
    canvas = _require_committed_canvas(
        observation.canvas,
        session_id=session_id,
        preset=observation.canvas.selected_preset,
        allow_none=True,
    )
    current_row = _row_for_canvas(canvas.selected_preset)
    if observation.job_canvas is None:
        job_canvas_text = "—"
    else:
        if type(observation.job_canvas) is not _CanvasPreset:
            raise TypeError("job Canvas must be a _CanvasPreset or None")
        job_canvas_text = _CANVAS_LABELS[observation.job_canvas]
    receipt_size = None
    if observation.receipt is not None:
        if not isinstance(observation.receipt, ExportReceipt):
            raise TypeError("product receipt must be an ExportReceipt or None")
        receipt_size = observation.receipt.output_size_bytes
    return observation.state, current_row, job_canvas_text, receipt_size


def _observe_canvas(
    canvas_state: _CanvasSessionState,
    *,
    session_id: str,
) -> _CanvasSessionSnapshot:
    value = canvas_state.observe(session_id=session_id)
    if value is None:
        raise ValueError("Canvas snapshot is missing or stale")
    return _require_committed_canvas(
        value,
        session_id=session_id,
        preset=value.selected_preset,
        allow_none=True,
    )


def _require_committed_canvas(
    value: object,
    *,
    session_id: str,
    preset: _CanvasPreset | None,
    allow_none: bool = False,
) -> _CanvasSessionSnapshot:
    if type(value) is not _CanvasSessionSnapshot:
        raise TypeError("Canvas owner must return a _CanvasSessionSnapshot")
    if value.session_id != session_id:
        raise ValueError("Canvas owner returned a stale session_id")
    if preset is None:
        if not allow_none:
            raise TypeError("Canvas owner must return the selected _CanvasPreset")
        if value.selected_preset is not None:
            raise ValueError("Canvas owner returned a different preset")
    else:
        if type(preset) is not _CanvasPreset:
            raise TypeError("Canvas preset must be a _CanvasPreset")
        if value.selected_preset is not preset:
            raise ValueError("Canvas owner returned a different preset")
    return value


def _row_for_canvas(value: _CanvasPreset | None) -> int:
    if value is None:
        return 0
    if type(value) is not _CanvasPreset:
        raise TypeError("Canvas preset must be a _CanvasPreset or None")
    try:
        return _CANVAS_PRESET_ROWS[value]
    except KeyError as error:
        raise ValueError("Canvas preset has no product row") from error


def _validate_canvas_row(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("Canvas row must be an integer")
    if value not in (0, 1, 2):
        raise ValueError("Canvas row must be placeholder, Landscape, or Portrait")


def _project_action(action: QAction, button: QPushButton) -> None:
    if not isinstance(action, QAction):
        raise TypeError("action must be a QAction")
    if not isinstance(button, QPushButton):
        raise TypeError("button must be a QPushButton")
    button.setText(action.text())
    button.setIcon(action.icon())
    button.setVisible(action.isVisible())
    button.setEnabled(action.isEnabled())
    button.setCheckable(action.isCheckable())
    button.setChecked(action.isChecked())
    button.setToolTip(action.toolTip())
    button.setStatusTip(action.statusTip())


def _disconnect_signal(signal: object, slot: object) -> None:
    try:
        signal.disconnect(slot)  # type: ignore[union-attr]
    except (RuntimeError, TypeError):
        pass


def _validate_identity(value: object, field: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    if not value.strip():
        raise ValueError(f"{field} must be non-empty")
