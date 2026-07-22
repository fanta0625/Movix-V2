from __future__ import annotations

from dataclasses import dataclass
from inspect import signature
from pathlib import Path
from typing import Protocol

try:
    from PySide6.QtCore import QObject, Signal
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    CommandId,
    CommandResult,
    CommandResultStatus,
    CommandShellEffect,
    CommandShellEffectKind,
    CommandStateSnapshot,
)

from .command_continuation import _QtCommandContinuationDriver
from .command_dispatch import _QtCommandDispatchBridge


@dataclass(frozen=True, slots=True)
class _QtCommandShellEffectFailure:
    """One stable, expected shell-effect failure code."""

    code: str

    def __post_init__(self) -> None:
        if not isinstance(self.code, str):
            raise TypeError("code must be a string")
        if not self.code.strip():
            raise ValueError("code must be non-empty")


class _QtCommandShellEffectPort(Protocol):
    """Narrow typed boundary for future shell and platform adapters."""

    def set_media_panel_visible(
        self,
        target_visible: bool,
    ) -> _QtCommandShellEffectFailure | None: ...

    def set_export_panel_visible(
        self,
        target_visible: bool,
    ) -> _QtCommandShellEffectFailure | None: ...

    def activate_light_theme(self) -> _QtCommandShellEffectFailure | None: ...

    def activate_dark_theme(self) -> _QtCommandShellEffectFailure | None: ...

    def show_about(self) -> _QtCommandShellEffectFailure | None: ...

    def open_output(
        self,
        output_path: Path,
    ) -> _QtCommandShellEffectFailure | None: ...

    def close_application(self) -> _QtCommandShellEffectFailure | None: ...


@dataclass(frozen=True, slots=True)
class _QtCommandShellEffectCompletion:
    """Post-effect fresh state for the future shell feedback projection."""

    command_id: CommandId
    effect_kind: CommandShellEffectKind
    snapshot: CommandStateSnapshot
    failure: _QtCommandShellEffectFailure | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        if not isinstance(self.effect_kind, CommandShellEffectKind):
            raise TypeError("effect_kind must be a CommandShellEffectKind")
        if not isinstance(self.snapshot, CommandStateSnapshot):
            raise TypeError("snapshot must be a CommandStateSnapshot")
        if self.failure is not None and not isinstance(
            self.failure,
            _QtCommandShellEffectFailure,
        ):
            raise TypeError(
                "failure must be a _QtCommandShellEffectFailure or None"
            )
        if _EFFECT_COMMAND_IDS[self.effect_kind] is not self.command_id:
            raise ValueError("effect_kind is not valid for command_id")


_EFFECT_COMMAND_IDS = {
    CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE: CommandId.VIEW_MEDIA_PANEL,
    CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE: CommandId.EXPORT_OPEN_PANEL,
    CommandShellEffectKind.ACTIVATE_LIGHT_THEME: CommandId.VIEW_THEME_LIGHT,
    CommandShellEffectKind.ACTIVATE_DARK_THEME: CommandId.VIEW_THEME_DARK,
    CommandShellEffectKind.SHOW_ABOUT: CommandId.HELP_ABOUT,
    CommandShellEffectKind.OPEN_OUTPUT: CommandId.EXPORT_OPEN_OUTPUT,
    CommandShellEffectKind.CLOSE_APPLICATION: CommandId.APPLICATION_EXIT,
}
_EFFECT_FAILURE_CODES = {
    CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE: "media_panel_unavailable",
    CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE: "export_panel_unavailable",
    CommandShellEffectKind.ACTIVATE_LIGHT_THEME: "theme_activation_failed",
    CommandShellEffectKind.ACTIVATE_DARK_THEME: "theme_activation_failed",
    CommandShellEffectKind.SHOW_ABOUT: "about_unavailable",
    CommandShellEffectKind.OPEN_OUTPUT: "output_open_failed",
    CommandShellEffectKind.CLOSE_APPLICATION: "terminal_close_unavailable",
}


class _QtCommandShellEffectDriver(QObject):
    """Terminally consume Router shell effects through a typed private port."""

    result_ready = Signal(object)
    effect_finished = Signal(object)

    def __init__(
        self,
        *,
        continuation_driver: _QtCommandContinuationDriver,
        bridge: _QtCommandDispatchBridge,
        effect_port: _QtCommandShellEffectPort,
        parent: QObject | None = None,
    ) -> None:
        if parent is not None and not isinstance(parent, QObject):
            raise TypeError("parent must be a QObject or None")
        if not isinstance(continuation_driver, _QtCommandContinuationDriver):
            raise TypeError(
                "continuation_driver must be a _QtCommandContinuationDriver"
            )
        if not isinstance(bridge, _QtCommandDispatchBridge):
            raise TypeError("bridge must be a _QtCommandDispatchBridge")
        _validate_effect_port(effect_port)
        super().__init__(parent)
        self._continuation_driver = continuation_driver
        self._bridge = bridge
        self._effect_port = effect_port
        self._closed = False
        self._result_slot = self._on_result_ready
        continuation_driver.result_ready.connect(self._result_slot)

    def close(self) -> None:
        if self._closed:
            return
        _disconnect_signal(self._continuation_driver.result_ready, self._result_slot)
        self._closed = True

    def _on_result_ready(self, result: object) -> None:
        if self._closed:
            return
        if not isinstance(result, CommandResult):
            raise TypeError("continuation_driver.result_ready must emit a CommandResult")
        if result.status is not CommandResultStatus.EFFECT_REQUIRED:
            self.result_ready.emit(result)
            return

        effect = result.effect
        if effect is None:
            raise ValueError("EFFECT_REQUIRED result requires an effect")
        self._consume_effect(result, effect)

    def _consume_effect(
        self,
        result: CommandResult,
        effect: CommandShellEffect,
    ) -> None:
        if _EFFECT_COMMAND_IDS[effect.kind] is not result.command_id:
            raise ValueError("effect kind is not valid for result command_id")

        returned = self._call_effect_port(effect)
        failure = _validate_effect_failure(effect.kind, returned)
        snapshot = self._bridge.refresh()
        if not isinstance(snapshot, CommandStateSnapshot):
            raise TypeError("bridge.refresh() must return a CommandStateSnapshot")
        completion = _QtCommandShellEffectCompletion(
            command_id=result.command_id,
            effect_kind=effect.kind,
            snapshot=snapshot,
            failure=failure,
        )
        self.effect_finished.emit(completion)

    def _call_effect_port(
        self,
        effect: CommandShellEffect,
    ) -> _QtCommandShellEffectFailure | None | object:
        kind = effect.kind
        if kind is CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE:
            return self._effect_port.set_media_panel_visible(
                _required_bool(effect.target_visible, "effect.target_visible")
            )
        if kind is CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE:
            return self._effect_port.set_export_panel_visible(
                _required_bool(effect.target_visible, "effect.target_visible")
            )
        if kind is CommandShellEffectKind.ACTIVATE_LIGHT_THEME:
            return self._effect_port.activate_light_theme()
        if kind is CommandShellEffectKind.ACTIVATE_DARK_THEME:
            return self._effect_port.activate_dark_theme()
        if kind is CommandShellEffectKind.SHOW_ABOUT:
            return self._effect_port.show_about()
        if kind is CommandShellEffectKind.OPEN_OUTPUT:
            return self._effect_port.open_output(
                _required_absolute_path(effect.output_path, "effect.output_path")
            )
        if kind is CommandShellEffectKind.CLOSE_APPLICATION:
            return self._effect_port.close_application()
        raise AssertionError("CommandShellEffectKind has no port mapping")


def _validate_effect_port(effect_port: object) -> None:
    methods = (
        ("set_media_panel_visible", (False,)),
        ("set_export_panel_visible", (False,)),
        ("activate_light_theme", ()),
        ("activate_dark_theme", ()),
        ("show_about", ()),
        ("open_output", (Path.cwd(),)),
        ("close_application", ()),
    )
    for name, arguments in methods:
        _validate_callable_accepts(
            getattr(effect_port, name, None),
            f"effect_port.{name}",
            *arguments,
        )


def _validate_callable_accepts(
    value: object,
    field: str,
    *arguments: object,
) -> None:
    if not callable(value):
        raise TypeError(f"{field} must be callable")
    try:
        signature(value).bind(*arguments)
    except (TypeError, ValueError) as error:
        raise TypeError(f"{field} has an incompatible signature") from error


def _validate_effect_failure(
    effect_kind: CommandShellEffectKind,
    returned: object,
) -> _QtCommandShellEffectFailure | None:
    if returned is None:
        return None
    if not isinstance(returned, _QtCommandShellEffectFailure):
        raise TypeError(
            "effect port must return a _QtCommandShellEffectFailure or None"
        )
    if returned.code != _EFFECT_FAILURE_CODES[effect_kind]:
        raise ValueError("effect port returned an invalid failure code")
    return returned


def _required_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")
    return value


def _required_absolute_path(value: object, field: str) -> Path:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must be a Path")
    if not value.is_absolute():
        raise ValueError(f"{field} must be absolute")
    return value


def _disconnect_signal(signal: object, slot: object) -> None:
    try:
        signal.disconnect(slot)  # type: ignore[union-attr]
    except (RuntimeError, SystemError, TypeError):
        pass
