from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

try:
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QMainWindow
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    CommandResultStatus,
    CommandShellEffect,
    CommandShellEffectKind,
    WorkspaceCommandResult,
    WorkspaceCommandRouter,
)
from movix.app.workspace_commands import _workspace_caught_error_text


from ._message_dialog import _DialogAction, _MessageDialog


@dataclass(frozen=True, slots=True)
class _EffectOutcome:
    effect_id: str
    succeeded: bool
    detail: str | None = None


class _WorkspaceCommandEffectExecutor:
    """Application-lifetime exactly-once Qt effect boundary."""

    def __init__(
        self,
        window: QMainWindow,
        router: WorkspaceCommandRouter,
        *,
        refresh_callback,
        panel_callback,
        theme_callback,
        close_callback,
        viewport_callback=None,
    ) -> None:
        self._window = window
        self._router = router
        self._refresh_callback = refresh_callback
        self._panel_callback = panel_callback
        self._theme_callback = theme_callback
        self._close_callback = close_callback
        self._viewport_callback = viewport_callback
        self._ledger: dict[str, _EffectOutcome | None] = {}

    def consume(self, result: WorkspaceCommandResult) -> _EffectOutcome:
        if (
            result.status is not CommandResultStatus.EFFECT_REQUIRED
            or result.shell_effect is None
        ):
            raise ValueError("effect executor requires EFFECT_REQUIRED result")
        effect = result.shell_effect
        if effect.effect_id in self._ledger:
            outcome = self._ledger[effect.effect_id]
            if outcome is None:
                raise RuntimeError("effect delivery is already in flight")
            return outcome
        self._ledger[effect.effect_id] = None
        try:
            self._execute(effect)
        except Exception as error:
            failure_code = "workspace_shell_effect_failed"
            self._router._observe_workspace_caught_exception(
                origin=effect.origin,
                code=failure_code,
                phase="shell_effect",
                lifecycle="terminal",
                exception=error,
                operation_id=None,
                continuation_id=None,
                target=effect.origin.target,
                effect_id=effect.effect_id,
                effect_kind=effect.kind.value,
                correlation=self._router._workspace_diagnostic_correlation(
                    effect.origin,
                    effect_id=effect.effect_id,
                    effect_kind=effect.kind.value,
                    target=effect.origin.target,
                ),
            )
            outcome = _EffectOutcome(
                effect.effect_id,
                False,
                _workspace_caught_error_text(failure_code),
            )
        else:
            outcome = _EffectOutcome(effect.effect_id, True)
        self._ledger[effect.effect_id] = outcome
        # Consumption becomes terminal before any post-effect refresh.  A refresh
        # failure therefore cannot replay the external side effect.
        workspace_snapshot = self._router.snapshot()
        target_snapshot = None
        target = effect.origin.target
        if target is not None:
            target_snapshot = self._router.snapshot_for(
                tab_id=target.tab_id,
                session_id=target.session_id,
                runtime_id=target.runtime_id,
                runtime_generation=target.runtime_generation,
            )
        self._refresh_callback(workspace_snapshot, target_snapshot, effect.origin)
        return outcome

    def _execute(self, effect: CommandShellEffect) -> None:
        kind = effect.kind
        if kind is CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE:
            if self._panel_callback(effect) is not True:
                raise RuntimeError("The requested panel has no product sink")
        elif kind in {
            CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
            CommandShellEffectKind.ACTIVATE_DARK_THEME,
        }:
            if self._theme_callback(effect) is not True:
                raise RuntimeError("The requested theme has no product sink")
        elif kind is CommandShellEffectKind.SHOW_ABOUT:
            _MessageDialog.choose(
                self._window,
                title=self._window.tr("About Movix"),
                message="Movix",
                actions=(_DialogAction(
                    "ok", self._window.tr("OK"), primary=True
                ),),
                default="ok",
            )
        elif kind is CommandShellEffectKind.SHOW_DIAGNOSTICS:
            if self._window._show_diagnostics_dialog() is not True:
                raise RuntimeError("The Diagnostics dialog could not be opened")
        elif kind is CommandShellEffectKind.SHOW_RECOVERY:
            if self._window._show_recovery_dialog() is not True:
                raise RuntimeError("The Recovery dialog could not be opened")
        elif kind is CommandShellEffectKind.OPEN_OUTPUT:
            path = effect.output_path
            if not isinstance(path, Path) or not QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(path))
            ):
                record = getattr(
                    self._window,
                    "_record_export_open_failure",
                    None,
                )
                if callable(record):
                    record(effect.origin)
                raise RuntimeError("The output path could not be opened")
        elif kind is CommandShellEffectKind.CLOSE_APPLICATION:
            self._close_callback()
        elif kind is CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT:
            if (
                self._viewport_callback is None
                or self._viewport_callback(effect) is not True
            ):
                raise RuntimeError("The Timeline viewport has no product sink")
        else:
            raise ValueError("unsupported shell effect kind")


__all__: list[str] = []
