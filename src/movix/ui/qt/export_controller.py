from __future__ import annotations

from collections.abc import Callable
from os.path import exists
from pathlib import Path

try:
    from PySide6.QtCore import QObject, QTimer, QUrl, Slot
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QFileDialog, QMessageBox
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.export import (
    ExportCoordinator,
    ExportCoordinatorError,
    ExportState,
    ExportStatus,
)

from .export_panel import ExportPanel


class QtExportController(QObject):
    """Qt intent/state projection; media and output work stays in the worker."""

    def __init__(
        self,
        *,
        coordinator: ExportCoordinator,
        panel: ExportPanel,
        parent: QObject | None = None,
        poll_interval_ms: int = 50,
        choose_target: Callable[[], str | None] | None = None,
        target_exists: Callable[[str], bool] = exists,
        confirm_replace: Callable[[str], bool] | None = None,
        open_target: Callable[[str], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(coordinator, ExportCoordinator):
            raise TypeError("coordinator must be an ExportCoordinator")
        if not isinstance(panel, ExportPanel):
            raise TypeError("panel must be an ExportPanel")
        if isinstance(poll_interval_ms, bool) or not isinstance(poll_interval_ms, int):
            raise TypeError("poll_interval_ms must be an integer")
        if poll_interval_ms <= 0:
            raise ValueError("poll_interval_ms must be positive")
        self._coordinator = coordinator
        self._panel = panel
        self._choose_target = choose_target or self._choose_target_dialog
        self._target_exists = target_exists
        self._confirm_replace = confirm_replace or self._confirm_replace_dialog
        self._open_target = open_target or self._open_system_target
        self._closed = False
        self._timer = QTimer(self)
        self._timer.setInterval(poll_interval_ms)
        self._timer.timeout.connect(self.pump)
        panel.browse_requested.connect(self.choose_target)
        panel.start_requested.connect(self.start)
        panel.cancel_requested.connect(self.cancel)
        panel.retry_requested.connect(self.retry)
        panel.open_output_requested.connect(self.open_output)
        self.display_state(coordinator.state)

    @property
    def coordinator(self) -> ExportCoordinator:
        return self._coordinator

    @property
    def timer_active(self) -> bool:
        return self._timer.isActive()

    @property
    def is_closed(self) -> bool:
        return self._closed

    @Slot()
    def choose_target(self) -> None:
        if self._closed:
            return
        selected = self._choose_target()
        if not selected:
            return
        path = Path(selected)
        if not path.suffix:
            path = path.with_suffix(".mp4")
        self._panel.set_target_path(str(path))

    @Slot()
    def start(self) -> None:
        if self._closed:
            return
        preset_id = self._panel.selected_preset_id
        target_path = self._panel.target_path.strip()
        if preset_id is None:
            self._panel.set_input_error("必须明确选择横屏或竖屏 preset。")
            return
        if not target_path or Path(target_path).suffix.lower() != ".mp4":
            self._panel.set_input_error("目标路径必须是 .mp4 文件。")
            return
        replace_existing = False
        if self._target_exists(target_path):
            if not self._confirm_replace(target_path):
                self._panel.set_input_error("已取消覆盖；现有目标保持不变。")
                return
            replace_existing = True
        try:
            state = self._coordinator.start(
                preset_id=preset_id,
                target_path=target_path,
                replace_existing=replace_existing,
            )
        except ExportCoordinatorError as error:
            self._panel.set_input_error(f"[{error.code.value}] {error.message}")
            return
        self.display_state(state)

    @Slot()
    def cancel(self) -> None:
        if not self._closed:
            self.display_state(self._coordinator.cancel())

    @Slot()
    def retry(self) -> None:
        if self._closed:
            return
        try:
            state = self._coordinator.retry()
        except ExportCoordinatorError as error:
            self._panel.set_input_error(f"[{error.code.value}] {error.message}")
            return
        self.display_state(state)

    @Slot()
    def open_output(self) -> None:
        if self._closed:
            return
        state = self._coordinator.state
        if state.status is ExportStatus.COMPLETED and state.target_path is not None:
            if not self._open_target(state.target_path):
                self._panel.set_input_error("系统播放器无法打开已导出的 MP4。")

    @Slot()
    def pump(self) -> None:
        if not self._closed:
            self.display_state(self._coordinator.state)

    def display_state(self, state: ExportState) -> None:
        self._panel.set_export_state(state)
        if state.status in (
            ExportStatus.PREFLIGHT,
            ExportStatus.RUNNING,
            ExportStatus.CANCELLING,
        ):
            self._timer.start()
        else:
            self._timer.stop()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._timer.stop()
        self._disconnect_signals()
        self.display_state(self._coordinator.close())

    def _disconnect_signals(self) -> None:
        connections = (
            (self._panel.browse_requested, self.choose_target),
            (self._panel.start_requested, self.start),
            (self._panel.cancel_requested, self.cancel),
            (self._panel.retry_requested, self.retry),
            (self._panel.open_output_requested, self.open_output),
        )
        for signal, slot in connections:
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def _choose_target_dialog(self) -> str | None:
        path, _ = QFileDialog.getSaveFileName(
            self._panel,
            "导出已验证 MP4",
            self._panel.target_path,
            "MP4 Video (*.mp4)",
        )
        return path or None

    def _confirm_replace_dialog(self, path: str) -> bool:
        result = QMessageBox.question(
            self._panel,
            "确认覆盖",
            f"目标已存在：\n{path}\n\n确认用完整验证后的新 MP4 原子覆盖吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return result is QMessageBox.StandardButton.Yes

    @staticmethod
    def _open_system_target(path: str) -> bool:
        return QDesktopServices.openUrl(QUrl.fromLocalFile(path))


__all__ = ["QtExportController"]
