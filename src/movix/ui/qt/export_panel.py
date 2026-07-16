from __future__ import annotations

try:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import (
        QComboBox,
        QGridLayout,
        QLabel,
        QLineEdit,
        QProgressBar,
        QPushButton,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.export import (
    ExportError,
    ExportPresetId,
    ExportState,
    ExportStatus,
)


class ExportPanel(QWidget):
    browse_requested = Signal()
    start_requested = Signal()
    cancel_requested = Signal()
    retry_requested = Signal()
    open_output_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state: ExportState | None = None

        self._preset = QComboBox(self)
        self._preset.addItem("请选择导出方向…", None)
        self._preset.addItem(
            "横屏 1920×1080",
            ExportPresetId.LANDSCAPE_1080P_V0_1.value,
        )
        self._preset.addItem(
            "竖屏 1080×1920",
            ExportPresetId.PORTRAIT_1080P_V0_1.value,
        )
        self._target = QLineEdit(self)
        self._target.setReadOnly(True)
        self._target.setPlaceholderText("请选择目标 .mp4 文件")
        self._browse = QPushButton("选择路径…", self)
        self._start = QPushButton("开始导出", self)
        self._cancel = QPushButton("取消", self)
        self._retry = QPushButton("重试", self)
        self._open_output = QPushButton("用系统播放器打开", self)
        self._progress = QProgressBar(self)
        self._progress.setRange(0, 1000)
        self._progress.setValue(0)
        self._progress.setFormat("0.0%")
        self._status = QLabel("尚未开始导出", self)
        self._error = QLabel("", self)
        self._error.setWordWrap(True)
        self._recovery = QLabel("", self)
        self._recovery.setWordWrap(True)

        layout = QGridLayout(self)
        layout.addWidget(QLabel("MP4 导出", self), 0, 0)
        layout.addWidget(self._preset, 0, 1)
        layout.addWidget(self._target, 1, 0, 1, 2)
        layout.addWidget(self._browse, 1, 2)
        layout.addWidget(self._start, 2, 0)
        layout.addWidget(self._cancel, 2, 1)
        layout.addWidget(self._retry, 2, 2)
        layout.addWidget(self._progress, 3, 0, 1, 3)
        layout.addWidget(self._status, 4, 0, 1, 2)
        layout.addWidget(self._open_output, 4, 2)
        layout.addWidget(self._error, 5, 0, 1, 3)
        layout.addWidget(self._recovery, 6, 0, 1, 3)

        self._browse.clicked.connect(self.browse_requested.emit)
        self._start.clicked.connect(self.start_requested.emit)
        self._cancel.clicked.connect(self.cancel_requested.emit)
        self._retry.clicked.connect(self.retry_requested.emit)
        self._open_output.clicked.connect(self.open_output_requested.emit)
        self._cancel.setEnabled(False)
        self._retry.setEnabled(False)
        self._open_output.setEnabled(False)

    @property
    def export_state(self) -> ExportState | None:
        return self._state

    @property
    def selected_preset_id(self) -> ExportPresetId | None:
        value = self._preset.currentData()
        return None if value is None else ExportPresetId(value)

    @property
    def target_path(self) -> str:
        return self._target.text()

    @property
    def status_text(self) -> str:
        return self._status.text()

    @property
    def error_text(self) -> str:
        return self._error.text()

    @property
    def recovery_text(self) -> str:
        return self._recovery.text()

    @property
    def progress_value(self) -> int:
        return self._progress.value()

    @property
    def start_enabled(self) -> bool:
        return self._start.isEnabled()

    @property
    def cancel_enabled(self) -> bool:
        return self._cancel.isEnabled()

    @property
    def retry_enabled(self) -> bool:
        return self._retry.isEnabled()

    @property
    def open_output_enabled(self) -> bool:
        return self._open_output.isEnabled()

    def set_selected_preset(self, preset_id: ExportPresetId | None) -> None:
        value = None if preset_id is None else preset_id.value
        index = self._preset.findData(value)
        if index < 0:
            raise ValueError(f"Unsupported export preset: {preset_id!r}")
        self._preset.setCurrentIndex(index)

    def set_target_path(self, path: str) -> None:
        self._target.setText(path)
        self._error.clear()
        self._recovery.clear()

    def set_input_error(self, message: str) -> None:
        self._error.setText(message)
        self._recovery.setText("请选择明确的导出方向和有效的 .mp4 目标路径。")

    def set_export_state(self, state: ExportState) -> None:
        if not isinstance(state, ExportState):
            raise TypeError("state must be an ExportState")
        self._state = state
        active = state.status in (
            ExportStatus.PREFLIGHT,
            ExportStatus.RUNNING,
            ExportStatus.CANCELLING,
        )
        closed = state.status is ExportStatus.CLOSED
        self._preset.setEnabled(not active and not closed)
        self._browse.setEnabled(not active and not closed)
        self._start.setEnabled(not active and not closed)
        self._cancel.setEnabled(
            state.status in (ExportStatus.PREFLIGHT, ExportStatus.RUNNING)
        )
        self._retry.setEnabled(
            not closed
            and state.status in (ExportStatus.ERROR, ExportStatus.CANCELLED)
            and state.error is not None
            and state.error.retryable
        )
        self._open_output.setEnabled(
            state.status is ExportStatus.COMPLETED and state.target_path is not None
        )
        self._status.setText(_status_text(state))
        if state.progress is None:
            progress_value = 0
        else:
            progress_value = int(state.progress.fraction_completed * 1000)
        self._progress.setValue(progress_value)
        self._progress.setFormat(f"{progress_value / 10:.1f}%")
        if state.error is None:
            self._error.clear()
            self._recovery.clear()
        else:
            self._error.setText(
                f"[{state.error.code}/{state.error.phase}] {state.error.message}"
            )
            self._recovery.setText(_recovery_text(state.error))


def _status_text(state: ExportState) -> str:
    labels = {
        ExportStatus.IDLE: "尚未开始导出",
        ExportStatus.PREFLIGHT: "正在检查媒体与编码能力…",
        ExportStatus.RUNNING: "正在导出启动时的工程版本…",
        ExportStatus.CANCELLING: "正在协作取消并清理临时文件…",
        ExportStatus.COMPLETED: "导出完成并已验证 MP4",
        ExportStatus.CANCELLED: "导出已取消，目标未发布",
        ExportStatus.ERROR: "导出失败，目标未发布",
        ExportStatus.CLOSED: "导出协调器已关闭",
    }
    return labels[state.status]


def _recovery_text(error: ExportError) -> str:
    code = error.code
    if code in {"media_offline", "relative_media_uri_without_project"}:
        return "请恢复源媒体，或从已保存工程提供的目录重新开始导出。"
    if code.startswith("media_binding_"):
        return "请重新导入素材或修复明确的物理流绑定；Movix 不会猜测其他流。"
    if code == "media_changed_during_export":
        return "请停止修改或替换源媒体，确认文件稳定后重试。"
    if code in {
        "export_provider_unavailable",
        "export_encoder_unavailable",
        "export_muxer_unavailable",
        "export_filter_unavailable",
        "export_encoder_open_failed",
    }:
        return "当前显式 provider 不可用；请安装受支持构建，不会自动切换编码器。"
    if code in {
        "export_output_validation_failed",
        "export_frame_count_mismatch",
        "export_timestamp_violation",
    }:
        return "输出验证未通过，目标未发布；请保留诊断并重试或报告问题。"
    if code in {
        "export_target_exists",
        "export_target_invalid",
        "export_permission_denied",
        "export_disk_full",
        "export_atomic_publish_unsupported",
    }:
        return "请确认目标路径、磁盘空间和覆盖选择后重试。"
    if code == "export_cancelled":
        return "可以重试；重试仍使用上一次启动时冻结的 ExportPlan。"
    return "请根据结构化错误修复问题；失败不会修改工程、history 或 dirty 状态。"


__all__ = ["ExportPanel"]
