from __future__ import annotations

try:
    from PySide6.QtCore import QCoreApplication, QSignalBlocker, Qt
    from PySide6.QtWidgets import (
        QComboBox,
        QFrame,
        QGridLayout,
        QLabel,
        QLineEdit,
        QProgressBar,
        QPushButton,
        QScrollArea,
        QSizePolicy,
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
    ExportPublicationReport,
    ExportState,
    ExportStatus,
)


class ExportPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-export-panel")
        self._state: ExportState | None = None
        self._product_binding_token: object | None = None

        self._preset = QComboBox(self)
        self._preset.setObjectName("movix-export-preset")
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
        self._target.setObjectName("movix-export-target")
        self._target.setReadOnly(True)
        self._target.setPlaceholderText("请选择目标 .mp4 文件")
        self._browse = QPushButton("选择路径…", self)
        self._browse.setObjectName("movix-export-browse")
        self._start = QPushButton("开始导出", self)
        self._start.setObjectName("movix-export-start")
        self._cancel = QPushButton("取消", self)
        self._cancel.setObjectName("movix-export-cancel")
        self._retry = QPushButton("重试", self)
        self._retry.setObjectName("movix-export-retry")
        self._open_output = QPushButton("用系统播放器打开", self)
        self._open_output.setObjectName("movix-export-open-output")
        self._default_button_presentations = tuple(
            _button_presentation(button)
            for button in (
                self._start,
                self._cancel,
                self._retry,
                self._open_output,
            )
        )
        self._progress = QProgressBar(self)
        self._progress.setObjectName("movix-export-progress")
        self._progress.setRange(0, 1000)
        self._progress.setValue(0)
        self._progress.setFormat("0.0%")
        self._status = QLabel("尚未开始导出", self)
        self._status.setObjectName("movix-export-status")
        self._error = QLabel("", self)
        self._error.setObjectName("movix-export-error")
        self._error.setWordWrap(True)
        self._recovery = QLabel("", self)
        self._recovery.setObjectName("movix-export-recovery")
        self._recovery.setWordWrap(True)
        self._job_canvas_title = QLabel("导出启动时画布", self)
        self._job_canvas_title.setObjectName("movix-export-job-canvas-title")
        self._job_canvas = QLabel("—", self)
        self._job_canvas.setObjectName("movix-export-job-canvas")
        self._job_canvas.setWordWrap(True)
        self._receipt_title = QLabel("验证摘要", self)
        self._receipt_title.setObjectName("movix-export-receipt-title")
        self._receipt = QLabel("—", self)
        self._receipt.setObjectName("movix-export-receipt")
        self._receipt.setWordWrap(True)
        self._publication = QLabel("", self)
        self._publication.setObjectName("movix-export-publication")
        self._publication.setWordWrap(True)
        self._job_canvas_title.hide()
        self._job_canvas.hide()
        self._receipt_title.hide()
        self._receipt.hide()
        self._publication.hide()

        self._heading = QLabel("MP4 导出", self)
        self._heading.setObjectName("movix-export-content-heading")
        layout = QGridLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(8)
        self._scroll_area = QScrollArea(self)
        self._scroll_area.setObjectName("movix-export-scroll")
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        content = QWidget(self._scroll_area)
        content.setObjectName("movix-export-scroll-content")
        self._scroll_area.setWidget(content)
        layout.addWidget(self._scroll_area, 0, 0)
        layout = QGridLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(8)
        layout.addWidget(self._heading, 0, 0)
        layout.addWidget(self._preset, 0, 1)
        layout.addWidget(self._target, 1, 0, 1, 2)
        layout.addWidget(self._browse, 1, 2)
        layout.addWidget(self._start, 2, 0)
        layout.addWidget(self._cancel, 2, 1)
        layout.addWidget(self._retry, 2, 2)
        layout.addWidget(self._progress, 3, 0, 1, 3)
        layout.addWidget(self._status, 4, 0, 1, 2)
        layout.addWidget(self._open_output, 5, 0, 1, 3)
        layout.addWidget(self._error, 6, 0, 1, 3)
        layout.addWidget(self._recovery, 7, 0, 1, 3)
        layout.addWidget(self._job_canvas_title, 8, 0)
        layout.addWidget(self._job_canvas, 8, 1, 1, 2)
        layout.addWidget(self._receipt_title, 9, 0)
        layout.addWidget(self._receipt, 9, 1, 1, 2)
        layout.addWidget(self._publication, 10, 0, 1, 3)
        layout.setRowStretch(11, 1)
        for label in (
            self._status, self._error, self._recovery, self._job_canvas,
            self._receipt, self._publication,
        ):
            label.setWordWrap(True)
            label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )

        self._cancel.setEnabled(False)
        self._retry.setEnabled(False)
        self._open_output.setEnabled(False)

    def attach_cover_panel(self, panel: QWidget) -> None:
        """Place the Sequence cover editor under the export controls.

        The cover is delivery metadata, so it belongs to this panel, but this
        widget still owns no cover state: the Workspace captures, publishes and
        commits, and the panel only presents the result.
        """

        layout = self._scroll_area.widget().layout()
        layout.addWidget(panel, 11, 0, 1, 3)
        layout.setRowStretch(12, 1)
        self._cover_panel = panel

    @property
    def cover_panel(self) -> QWidget | None:
        return getattr(self, "_cover_panel", None)

    @property
    def export_state(self) -> ExportState | None:
        return self._state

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
    def publication_text(self) -> str:
        return self._publication.text()

    @property
    def progress_value(self) -> int:
        return self._progress.value()

    def _product_assert_bindable(self) -> None:
        if self._product_binding_token is not None:
            raise RuntimeError("ExportPanel already has a product adapter binding")
        if self._preset.count() != 3:
            raise ValueError("ExportPanel Canvas selector must contain exactly three rows")

    def _product_command_buttons(
        self,
    ) -> tuple[QPushButton, QPushButton, QPushButton, QPushButton]:
        return self._start, self._cancel, self._retry, self._open_output

    def _product_bind(self, token: object) -> None:
        self._product_assert_bindable()
        self._product_binding_token = token
        self._preset.hide()
        self._browse.hide()
        self._job_canvas_title.show()
        self._job_canvas.show()
        self._receipt_title.show()
        self._receipt.show()
        self._publication.show()

    def _product_project_commands(
        self,
        token: object,
        presentations: tuple[tuple[bool, bool, str], ...],
    ) -> None:
        self._require_product_binding(token)
        buttons = self._product_command_buttons()
        if len(presentations) != len(buttons):
            raise ValueError("Export command presentations must match all buttons")
        for button, presentation in zip(buttons, presentations):
            enabled, visible, reason = presentation
            if not isinstance(enabled, bool) or not isinstance(visible, bool):
                raise TypeError("Export command presentation flags must be bool")
            if not isinstance(reason, str):
                raise TypeError("Export command reason must be a string")
            button.setEnabled(enabled)
            button.setVisible(visible)
            button.setToolTip(reason)
            button.setStatusTip(reason)

    def _product_release(self, token: object) -> None:
        if self._product_binding_token is not token:
            raise RuntimeError("ExportPanel product binding token does not match")
        self._product_binding_token = None
        self._preset.show()
        self._browse.show()
        self._job_canvas_title.hide()
        self._job_canvas.hide()
        self._receipt_title.hide()
        self._receipt.hide()
        self._publication.hide()
        for button, presentation in zip(
            self._product_command_buttons(),
            self._default_button_presentations,
        ):
            _apply_button_presentation(button, presentation)
        self._apply_control_policy(self._state)

    def _product_connect_canvas_activated(self, token: object, slot: object) -> None:
        self._require_product_binding(token)
        self._preset.activated.connect(slot)  # type: ignore[arg-type]

    def _product_disconnect_canvas_activated(self, token: object, slot: object) -> None:
        self._require_product_binding(token)
        _disconnect_signal(self._preset.activated, slot)

    def _product_set_canvas_row(self, token: object, row: int) -> None:
        self._require_product_binding(token)
        _validate_canvas_row(row)
        blocker = QSignalBlocker(self._preset)
        self._preset.setCurrentIndex(row)
        del blocker

    def _product_project_task(
        self,
        token: object,
        *,
        state: ExportState,
        current_canvas_row: int,
        job_canvas_text: str,
        receipt_output_size_bytes: int | None,
        publication: ExportPublicationReport | None = None,
    ) -> None:
        self._require_product_binding(token)
        if not isinstance(state, ExportState):
            raise TypeError("state must be an ExportState")
        _validate_canvas_row(current_canvas_row)
        if not isinstance(job_canvas_text, str) or not job_canvas_text:
            raise ValueError("job_canvas_text must be a non-empty string")
        if receipt_output_size_bytes is not None:
            if isinstance(receipt_output_size_bytes, bool) or not isinstance(
                receipt_output_size_bytes, int
            ):
                raise TypeError("receipt_output_size_bytes must be an integer or None")
            if receipt_output_size_bytes < 0:
                raise ValueError("receipt_output_size_bytes must be non-negative")
        if publication is not None and not isinstance(
            publication, ExportPublicationReport
        ):
            raise TypeError(
                "publication must be an ExportPublicationReport or None"
            )
        self._state = state
        target = state.target_path
        if target is not None and not isinstance(target, str):
            raise TypeError("ExportState.target_path must be a string or None")
        status_text, progress_value, error_text, recovery_text = _task_values(state)
        receipt_text = (
            "—"
            if receipt_output_size_bytes is None
            else f"已验证输出：{receipt_output_size_bytes} 字节"
        )

        self._product_set_canvas_row(token, current_canvas_row)
        self._target.setText("" if target is None else target)
        self._progress.setValue(progress_value)
        self._progress.setFormat(f"{progress_value / 10:.1f}%")
        self._status.setText(status_text)
        self._error.setText(error_text)
        self._recovery.setText(recovery_text)
        self._job_canvas.setText(job_canvas_text)
        self._receipt.setText(receipt_text)
        self._publication.setText(_publication_text(state, publication))

    def _apply_control_policy(self, state: ExportState | None) -> None:
        if state is None:
            self._preset.setEnabled(True)
            self._browse.setEnabled(True)
            self._start.setEnabled(True)
            self._cancel.setEnabled(False)
            self._retry.setEnabled(False)
            self._open_output.setEnabled(False)
            return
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

    def _require_product_binding(self, token: object) -> None:
        if self._product_binding_token is not token:
            raise RuntimeError("ExportPanel product binding token does not match")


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


def _task_values(state: ExportState) -> tuple[str, int, str, str]:
    status_text = _status_text(state)
    progress_value = (
        0
        if state.progress is None
        else int(state.progress.fraction_completed * 1000)
    )
    if state.error is None:
        return status_text, progress_value, "", ""
    return (
        status_text,
        progress_value,
        f"[{state.error.code}/{state.error.phase}] {state.error.message}",
        _recovery_text(state.error),
    )


def _publication_text(
    state: ExportState,
    report: ExportPublicationReport | None,
) -> str:
    if report is None:
        return ""
    lines: list[str] = []
    if state.status is ExportStatus.COMPLETED:
        if report.has_cleanup_failure:
            lines.append(
                QCoreApplication.translate(
                    "ExportPanel",
                    "Export completed, but a temporary artifact could not "
                    "be removed.",
                )
            )
    elif state.status in (ExportStatus.ERROR, ExportStatus.CANCELLED):
        lines.append(
            QCoreApplication.translate(
                "ExportPanel",
                "The existing target was left unchanged."
                if report.target_preserved
                else "The target may have been modified.",
            )
        )
        lines.append(
            QCoreApplication.translate(
                "ExportPanel",
                "The temporary output was removed."
                if report.temporary_cleaned
                else "A temporary artifact remains.",
            )
        )
    for artifact in report.cleanup_failures:
        template = QCoreApplication.translate(
            "ExportPanel",
            "Residual artifact: %1",
        )
        lines.append(template.replace("%1", artifact.path))
    return "\n".join(lines)


def _validate_canvas_row(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("Canvas row must be an integer")
    if value not in (0, 1, 2):
        raise ValueError("Canvas row must be placeholder, Landscape, or Portrait")


def _disconnect_signal(signal: object, slot: object) -> None:
    try:
        signal.disconnect(slot)  # type: ignore[union-attr]
    except (RuntimeError, TypeError):
        pass


def _button_presentation(button: QPushButton) -> tuple[object, ...]:
    return (
        button.text(),
        button.icon(),
        not button.isHidden(),
        button.isCheckable(),
        button.isChecked(),
        button.toolTip(),
        button.statusTip(),
    )


def _apply_button_presentation(
    button: QPushButton,
    presentation: tuple[object, ...],
) -> None:
    text, icon, visible, checkable, checked, tool_tip, status_tip = presentation
    button.setText(text)  # type: ignore[arg-type]
    button.setIcon(icon)  # type: ignore[arg-type]
    button.setVisible(visible)  # type: ignore[arg-type]
    button.setCheckable(checkable)  # type: ignore[arg-type]
    button.setChecked(checked)  # type: ignore[arg-type]
    button.setToolTip(tool_tip)  # type: ignore[arg-type]
    button.setStatusTip(status_tip)  # type: ignore[arg-type]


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
    if code == "export_target_stale":
        return QCoreApplication.translate(
            "WorkspaceWindow",
            "目标在覆盖确认后发生变化。请重新确认准确路径和当前文件状态后再建立新的导出。",
        )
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
