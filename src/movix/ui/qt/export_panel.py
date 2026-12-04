"""Delivery panel: purpose, preset, range, targets, queue and results.

Owner: the Qt composition binds this view to one frozen delivery decision and
projects the Delivery task owner's state back into it. The panel owns only
draft UI state (which purpose, preset, settings, range, target and selection the
user is looking at); it never creates a task, writes a Project or runs a
backend.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

try:
    from PySide6.QtCore import QCoreApplication, QSignalBlocker, Qt
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QProgressBar,
        QPushButton,
        QRadioButton,
        QScrollArea,
        QSizePolicy,
        QSpinBox,
        QToolButton,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.export import (
    BUILTIN_DELIVERY_PRESETS,
    DELIVERY_SUMMARY_LIMIT,
    DeliveryCaptionPolicy,
    DeliveryPreset,
    DeliveryPurpose,
    DeliveryRange,
    DeliveryRangeScope,
    DeliverySettings,
    DeliverySummary,
    DeliveryTargetKind,
    DeliveryTargetState,
    DeliveryTask,
    DeliveryTaskState,
    ExportError,
    ExportPublicationReport,
    ExportState,
    ExportStatus,
)


def _translate(text: str) -> str:
    return QCoreApplication.translate("ExportPanel", text)


@dataclass(frozen=True, slots=True)
class DeliveryDraft:
    """The exact draft the user is looking at; not yet a frozen task."""

    preset: DeliveryPreset
    settings: DeliverySettings
    requested_range: DeliveryRange
    video_target_path: str | None

    @property
    def is_custom(self) -> bool:
        return self.settings != self.preset.settings


@dataclass(frozen=True, slots=True)
class _DeliveryCallbacks:
    check: Callable[[], None]
    enqueue: Callable[[], None]
    quick_export: Callable[[], None]
    retry_task: Callable[[str], None]
    reexport_task: Callable[[str], None]
    remove_queued: Callable[[str], None]
    move_queued: Callable[[str, int], None]
    save_report: Callable[[str], None]
    clear_recent: Callable[[], None]
    save_preset: Callable[[str], None]
    delete_preset: Callable[[str], None]
    restore_preset: Callable[[], None]
    set_scheduling_paused: Callable[[bool], None]
    redeliver_failed: Callable[[str], None]


_PURPOSE_ORDER = (
    DeliveryPurpose.LOCAL_REVIEW_SHARE,
    DeliveryPurpose.HIGH_QUALITY_MASTER,
    DeliveryPurpose.CAPTION_DELIVERY,
)

_CAPTION_ORDER = (
    DeliveryCaptionPolicy.NONE,
    DeliveryCaptionPolicy.BURN_IN,
    DeliveryCaptionPolicy.SIDECAR,
    DeliveryCaptionPolicy.BURN_IN_AND_SIDECAR,
)


def _purpose_text(purpose: DeliveryPurpose) -> str:
    labels = {
        DeliveryPurpose.LOCAL_REVIEW_SHARE: _translate(
            "Local review / share"
        ),
        DeliveryPurpose.HIGH_QUALITY_MASTER: _translate(
            "High quality local master"
        ),
        DeliveryPurpose.CAPTION_DELIVERY: _translate("Caption delivery"),
    }
    return labels[purpose]


def _preset_text(preset: DeliveryPreset) -> str:
    if preset.builtin:
        purpose = preset.purpose
        return _purpose_text(purpose)
    return preset.name


def _caption_text(policy: DeliveryCaptionPolicy) -> str:
    labels = {
        DeliveryCaptionPolicy.NONE: _translate("No captions"),
        DeliveryCaptionPolicy.BURN_IN: _translate("Burn-in captions"),
        DeliveryCaptionPolicy.SIDECAR: _translate("SRT sidecar"),
        DeliveryCaptionPolicy.BURN_IN_AND_SIDECAR: _translate(
            "Burn-in and SRT sidecar"
        ),
    }
    return labels[policy]


def _task_state_text(state: DeliveryTaskState) -> str:
    labels = {
        DeliveryTaskState.QUEUED: _translate("Queued"),
        DeliveryTaskState.PREFLIGHT: _translate("Preflight"),
        DeliveryTaskState.PREPARING: _translate("Preparing"),
        DeliveryTaskState.RUNNING: _translate("Rendering"),
        DeliveryTaskState.CANCELLING: _translate("Cancelling"),
        DeliveryTaskState.SUCCEEDED: _translate("Succeeded"),
        DeliveryTaskState.PARTIALLY_SUCCEEDED: _translate(
            "Partially succeeded"
        ),
        DeliveryTaskState.FAILED: _translate("Failed"),
        DeliveryTaskState.CANCELLED: _translate("Cancelled"),
        DeliveryTaskState.STALE: _translate("Stale"),
    }
    return labels[state]


def _target_state_text(state: DeliveryTargetState) -> str:
    labels = {
        DeliveryTargetState.PENDING: _translate("pending"),
        DeliveryTargetState.PUBLISHED: _translate("published"),
        DeliveryTargetState.FAILED: _translate("failed"),
        DeliveryTargetState.CANCELLED: _translate("cancelled"),
        DeliveryTargetState.NOT_ATTEMPTED: _translate("not attempted"),
    }
    return labels[state]


def _target_kind_text(kind: DeliveryTargetKind) -> str:
    return (
        _translate("Video")
        if kind is DeliveryTargetKind.VIDEO
        else _translate("Subtitles (SRT)")
    )


class _ResponsiveRow(QWidget):
    """One row of controls that stacks when the dock is narrow."""

    def __init__(
        self, widgets: tuple[QWidget, ...], parent: QWidget
    ) -> None:
        super().__init__(parent)
        self._widgets = widgets
        self._columns = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(6)
        self._grid.setVerticalSpacing(6)
        self.set_columns(len(widgets))

    def set_columns(self, columns: int) -> None:
        columns = max(1, min(columns, len(self._widgets)))
        if columns == self._columns:
            return
        self._columns = columns
        while self._grid.count():
            self._grid.takeAt(0)
        for column in range(len(self._widgets)):
            self._grid.setColumnStretch(column, int(column < columns))
        for index, widget in enumerate(self._widgets):
            self._grid.addWidget(widget, index // columns, index % columns)


class _ExportRowLabel:
    """The dialog's one label column, so every row lines up."""

    def __init__(self, parent: QWidget) -> None:
        self.purpose = _row_label(parent, _translate("Purpose"))
        self.preset = _row_label(parent, _translate("Preset"))
        self.range = _row_label(parent, _translate("Range"))
        self.captions = _row_label(parent, _translate("Captions"))
        self.target = _row_label(parent, _translate("Target"))


def _row_label(parent: QWidget, text: str) -> QLabel:
    label = QLabel(text, parent)
    label.setObjectName("movix-export-row-label")
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    label.setMinimumWidth(64)
    return label


class ExportPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-export-panel")
        self._state: ExportState | None = None
        self._product_binding_token: object | None = None
        self._library: tuple[DeliveryPreset, ...] = BUILTIN_DELIVERY_PRESETS
        self._selected_preset: DeliveryPreset = BUILTIN_DELIVERY_PRESETS[0]
        self._settings: DeliverySettings = self._selected_preset.settings
        self._purpose: DeliveryPurpose = self._selected_preset.purpose
        self._edit_rate_text = ""
        self._program_end_frames: int | None = None
        self._has_main_captions = False
        self._callbacks: _DeliveryCallbacks | None = None
        self._selected_task_id: str | None = None
        self._current_task_id: str | None = None
        self._recoverable_tasks: dict[str, bool] = {}
        self._target_path: str | None = None
        self._delivery_summary_text = ""
        self._blocker_text = ""

        self._purpose_combo = QComboBox(self)
        self._purpose_combo.setObjectName("movix-export-purpose")
        for purpose in _PURPOSE_ORDER:
            self._purpose_combo.addItem(_purpose_text(purpose), purpose.value)

        self._preset = QComboBox(self)
        self._preset.setObjectName("movix-export-preset")
        self._preset_name = QLineEdit(self)
        self._preset_name.setObjectName("movix-export-preset-name")
        self._preset_name.setPlaceholderText(_translate("New preset name"))
        self._preset_save = QPushButton(_translate("Save preset"), self)
        self._preset_save.setObjectName("movix-export-preset-save")
        self._preset_delete = QPushButton(_translate("Delete preset"), self)
        self._preset_delete.setObjectName("movix-export-preset-delete")
        self._preset_restore = QPushButton(
            _translate("Restore defaults"), self
        )
        self._preset_restore.setObjectName("movix-export-preset-restore")
        self._preset_summary = QLabel("", self)
        self._preset_summary.setObjectName("movix-export-preset-summary")
        self._preset_summary.setWordWrap(True)

        self._range_full = QRadioButton(_translate("Full Sequence"), self)
        self._range_full.setObjectName("movix-export-range-full")
        self._range_full.setChecked(True)
        self._range_explicit = QRadioButton(
            _translate("Sequence In/Out"), self
        )
        self._range_explicit.setObjectName("movix-export-range-explicit")
        self._range_in = QSpinBox(self)
        self._range_in.setObjectName("movix-export-range-in")
        self._range_in.setRange(0, 100_000_000)
        self._range_in.setEnabled(False)
        self._range_out = QSpinBox(self)
        self._range_out.setObjectName("movix-export-range-out")
        self._range_out.setRange(0, 100_000_000)
        self._range_out.setEnabled(False)
        self._range_summary = QLabel("", self)
        self._range_summary.setObjectName("movix-export-range-summary")
        self._range_summary.setWordWrap(True)
        self._captions = QComboBox(self)
        self._captions.setObjectName("movix-export-captions")
        for policy in _CAPTION_ORDER:
            self._captions.addItem(_caption_text(policy), policy.value)

        self._target = QLineEdit(self)
        self._target.setObjectName("movix-export-target")
        self._target.setReadOnly(True)
        self._target.setPlaceholderText(_translate("Choose a delivery .mp4 file"))
        self._browse = QPushButton(_translate("Choose target…"), self)
        self._browse.setObjectName("movix-export-browse")
        self._targets = QLabel("", self)
        self._targets.setObjectName("movix-export-targets")
        self._targets.setWordWrap(True)
        self._check = QPushButton(_translate("Check delivery"), self)
        self._check.setObjectName("movix-export-check")
        self._enqueue = QPushButton(_translate("Add to queue"), self)
        self._enqueue.setObjectName("movix-export-enqueue")
        self._quick_export = QPushButton(_translate("Quick Export"), self)
        self._quick_export.setObjectName("movix-export-quick")
        self._start = QPushButton(_translate("Start export"), self)
        self._start.setProperty("movixAction", "primary")
        self._start.setObjectName("movix-export-start")
        self._cancel = QPushButton(_translate("Cancel"), self)
        self._cancel.setObjectName("movix-export-cancel")
        self._retry = QPushButton(_translate("Retry"), self)
        self._retry.setObjectName("movix-export-retry")
        self._open_output = QPushButton(_translate("Open output"), self)
        self._open_output.setObjectName("movix-export-open-output")
        self._save_report = QPushButton(_translate("Save report…"), self)
        self._save_report.setObjectName("movix-export-save-report")
        self._save_report.setEnabled(False)
        self._reexport = QPushButton(_translate("Deliver to new target…"), self)
        self._reexport.setObjectName("movix-export-reexport")
        self._reexport.setEnabled(False)
        self._redeliver = QPushButton(
            _translate("Deliver failed outputs…"),
            self,
        )
        self._redeliver.setObjectName("movix-export-redeliver")
        self._redeliver.setEnabled(False)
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
        # Queue and history are collapsed until they carry something to act on.
        # A count in the title keeps a collapsed section honest.
        self._queue_expanded = False
        self._queue_touched = False
        self._recent_expanded = False
        self._recent_expanded_touched = False
        self._queue_count = 0
        self._recent_count = 0
        self._task_status = QLabel(_translate("No delivery task"), self)
        self._task_status.setObjectName("movix-export-task-status")
        self._task_status.setWordWrap(True)
        self._status = QLabel(_translate("No export started"), self)
        self._status.setObjectName("movix-export-status")
        self._error = QLabel("", self)
        self._error.setObjectName("movix-export-error")
        self._error.setWordWrap(True)
        self._recovery = QLabel("", self)
        self._recovery.setObjectName("movix-export-recovery")
        self._recovery.setWordWrap(True)
        self._job_canvas_title = QLabel(_translate("Frozen canvas"), self)
        self._job_canvas_title.setObjectName("movix-export-job-canvas-title")
        self._job_canvas = QLabel("—", self)
        self._job_canvas.setObjectName("movix-export-job-canvas")
        self._job_canvas.setWordWrap(True)
        self._receipt_title = QLabel(_translate("Verified summary"), self)
        self._receipt_title.setObjectName("movix-export-receipt-title")
        self._receipt = QLabel("—", self)
        self._receipt.setObjectName("movix-export-receipt")
        self._receipt.setWordWrap(True)
        self._publication = QLabel("", self)
        self._publication.setObjectName("movix-export-publication")
        self._publication.setWordWrap(True)
        self._summary_title = QLabel(_translate("Frozen summary"), self)
        self._summary_title.setObjectName("movix-export-summary-title")
        self._summary = QLabel("", self)
        self._summary.setObjectName("movix-export-summary")
        self._summary.setWordWrap(True)
        self._blockers = QLabel("", self)
        self._blockers.setObjectName("movix-export-blockers")
        self._blockers.setWordWrap(True)
        self._queue_title = QToolButton(self)
        self._queue_title.setObjectName("movix-export-queue-title")
        self._queue_title.setCheckable(True)
        self._queue_title.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._queue_title.setArrowType(Qt.ArrowType.RightArrow)
        self._queue_title.toggled.connect(self._queue_section_toggled)
        self._queue = QListWidget(self)
        self._queue.setObjectName("movix-export-queue")
        self._queue.setSelectionMode(
            QListWidget.SelectionMode.SingleSelection
        )
        self._queue.setMaximumHeight(120)
        self._queue_up = QPushButton(_translate("Move up"), self)
        self._queue_up.setObjectName("movix-export-queue-up")
        self._queue_down = QPushButton(_translate("Move down"), self)
        self._queue_down.setObjectName("movix-export-queue-down")
        self._queue_remove = QPushButton(_translate("Remove"), self)
        self._queue_remove.setObjectName("movix-export-queue-remove")
        self._queue_retry = QPushButton(_translate("Retry task"), self)
        self._queue_retry.setObjectName("movix-export-queue-retry")
        self._queue_redeliver = QPushButton(
            _translate("Deliver failed outputs…"),
            self,
        )
        self._queue_redeliver.setObjectName("movix-export-queue-redeliver")
        self._queue_redeliver.setEnabled(False)
        self._pause = QCheckBox(_translate("Pause queue"), self)
        self._pause.setObjectName("movix-export-pause")
        self._recent_title = QToolButton(self)
        self._recent_title.setObjectName("movix-export-recent-title")
        self._recent_title.setCheckable(True)
        self._recent_title.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._recent_title.setArrowType(Qt.ArrowType.RightArrow)
        self._recent_title.toggled.connect(self._recent_section_toggled)
        self._recent = QListWidget(self)
        self._recent.setObjectName("movix-export-recent")
        self._recent.setMaximumHeight(120)
        self._clear_recent = QPushButton(_translate("Clear recent"), self)
        self._clear_recent.setObjectName("movix-export-clear-recent")

        self._job_canvas_title.hide()
        self._job_canvas.hide()
        self._receipt_title.hide()
        self._receipt.hide()
        self._publication.hide()
        self._summary_title.hide()
        self._summary.hide()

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
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 0)
        for column in (1, 2, 3):
            grid.setColumnStretch(column, 1)
        row = 0
        label_column = _ExportRowLabel(self)
        grid.addWidget(label_column.purpose, row, 0)
        grid.addWidget(self._purpose_combo, row, 1, 1, 3)
        row += 1
        grid.addWidget(label_column.preset, row, 0)
        grid.addWidget(self._preset, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._preset_summary, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._preset_name, row, 1, 1, 3)
        row += 1
        self._preset_actions = _ResponsiveRow(
            (self._preset_restore, self._preset_save, self._preset_delete),
            self,
        )
        grid.addWidget(self._preset_actions, row, 1, 1, 3)
        row += 1
        grid.addWidget(label_column.range, row, 0)
        range_row = QHBoxLayout()
        range_row.setContentsMargins(0, 0, 0, 0)
        range_row.setSpacing(8)
        range_row.addWidget(self._range_full)
        range_row.addWidget(self._range_explicit)
        range_row.addStretch(1)
        grid.addLayout(range_row, row, 1, 1, 3)
        row += 1
        in_out_row = QHBoxLayout()
        in_out_row.setContentsMargins(0, 0, 0, 0)
        in_out_row.setSpacing(8)
        in_out_row.addWidget(self._range_in)
        in_out_row.addWidget(self._range_out)
        in_out_row.addStretch(1)
        grid.addLayout(in_out_row, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._range_summary, row, 1, 1, 3)
        row += 1
        grid.addWidget(label_column.captions, row, 0)
        grid.addWidget(self._captions, row, 1, 1, 3)
        row += 1
        grid.addWidget(label_column.target, row, 0)
        self._target_row = _ResponsiveRow((self._target, self._browse), self)
        grid.addWidget(self._target_row, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._targets, row, 1, 1, 3)
        row += 1
        row = self._add_rule_row(grid, row, columns=4)
        self._action_groups = (
            (self._check, self._enqueue, self._quick_export),
            (self._start, self._cancel, self._retry),
            (self._open_output, self._save_report, self._reexport),
        )
        self._action_grid = QGridLayout()
        self._action_grid.setContentsMargins(0, 0, 0, 0)
        self._action_grid.setHorizontalSpacing(6)
        self._action_grid.setVerticalSpacing(6)
        self._action_columns = 0
        self._layout_action_groups(3)
        grid.addLayout(self._action_grid, row, 1, 1, 3)
        self._action_row = row
        row += 1
        grid.addWidget(self._progress, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._task_status, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._status, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._redeliver, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._error, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._recovery, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._job_canvas_title, row, 0)
        grid.addWidget(self._job_canvas, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._receipt_title, row, 0)
        grid.addWidget(self._receipt, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._publication, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._summary_title, row, 0)
        grid.addWidget(self._summary, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._blockers, row, 1, 1, 3)
        row += 1
        row = self._add_rule_row(grid, row, columns=4)
        grid.addWidget(self._queue_title, row, 1, 1, 2)
        grid.addWidget(self._pause, row, 3)
        row += 1
        grid.addWidget(self._queue, row, 1, 1, 3)
        row += 1
        grid.addWidget(self._queue_up, row, 1)
        grid.addWidget(self._queue_down, row, 2)
        grid.addWidget(self._queue_remove, row, 3)
        row += 1
        grid.addWidget(self._queue_retry, row, 1)
        grid.addWidget(self._queue_redeliver, row, 2, 1, 2)
        row += 1
        grid.addWidget(self._recent_title, row, 1, 1, 2)
        grid.addWidget(self._clear_recent, row, 3)
        row += 1
        grid.addWidget(self._recent, row, 1, 1, 3)
        self._cover_row = row + 1
        grid.setRowStretch(self._cover_row + 1, 1)
        for label in (
            self._status,
            self._task_status,
            self._error,
            self._recovery,
            self._job_canvas,
            self._receipt,
            self._publication,
            self._summary,
            self._blockers,
            self._targets,
            self._preset_summary,
            self._range_summary,
        ):
            label.setWordWrap(True)
            label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )

        self._cancel.setEnabled(False)
        self._retry.setEnabled(False)
        self._open_output.setEnabled(False)
        self._reload_presets()
        self._connect_draft_signals()
        self._refresh_section_visibility()

    # ------------------------------------------------------------------
    # Draft surface
    # ------------------------------------------------------------------
    def _layout_action_groups(self, columns: int) -> None:
        """Keep the delivery actions readable at the narrowest dock width."""

        if columns == self._action_columns:
            return
        self._action_columns = columns
        while self._action_grid.count():
            self._action_grid.takeAt(0)
        for column in range(3):
            self._action_grid.setColumnStretch(column, int(column < columns))
        row = 0
        for group in self._action_groups:
            for index, button in enumerate(group):
                self._action_grid.addWidget(
                    button, row + index // columns, index % columns
                )
            row += (len(group) + columns - 1) // columns

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_action_grid"):
            width = self.width()
            columns = 3 if width >= 620 else 2 if width >= 500 else 1
            self._layout_action_groups(columns)
            self._preset_actions.set_columns(columns)
            self._target_row.set_columns(1 if columns == 1 else 2)

    def _add_rule_row(
        self, grid: QGridLayout, row: int, *, columns: int = 3
    ) -> int:
        """Separate the setup, task and queue groups with one thin rule."""

        rule = QFrame(self)
        rule.setObjectName("movix-export-rule")
        rule.setFrameShape(QFrame.Shape.HLine)
        rule.setFrameShadow(QFrame.Shadow.Plain)
        rule.setFixedHeight(1)
        grid.addWidget(rule, row, 0, 1, columns)
        return row + 1

    def _connect_draft_signals(self) -> None:
        self._purpose_combo.currentIndexChanged.connect(self._purpose_changed)
        self._preset.currentIndexChanged.connect(self._preset_changed)
        self._captions.currentIndexChanged.connect(self._captions_changed)
        self._range_full.toggled.connect(self._range_mode_changed)
        self._range_in.valueChanged.connect(self._range_values_changed)
        self._range_out.valueChanged.connect(self._range_values_changed)
        self._preset_save.clicked.connect(self._save_preset_clicked)
        self._preset_delete.clicked.connect(self._delete_preset_clicked)
        self._preset_restore.clicked.connect(self._restore_preset_clicked)
        self._check.clicked.connect(self._check_clicked)
        self._enqueue.clicked.connect(self._enqueue_clicked)
        self._quick_export.clicked.connect(self._quick_export_clicked)
        self._save_report.clicked.connect(self._save_report_clicked)
        self._reexport.clicked.connect(self._reexport_clicked)
        self._redeliver.clicked.connect(self._redeliver_clicked)
        self._queue_redeliver.clicked.connect(self._redeliver_clicked)
        self._clear_recent.clicked.connect(self._clear_recent_clicked)
        self._pause.toggled.connect(self._pause_toggled)
        self._queue_up.clicked.connect(lambda: self._move_selected(-1))
        self._queue_down.clicked.connect(lambda: self._move_selected(1))
        self._queue_remove.clicked.connect(self._remove_selected)
        self._queue_retry.clicked.connect(self._retry_selected)
        self._queue.itemSelectionChanged.connect(self._queue_selection_changed)

    def _reload_presets(self) -> None:
        blocker = QSignalBlocker(self._preset)
        self._preset.clear()
        for preset in self._library:
            self._preset.addItem(_preset_text(preset), preset.preset_id)
        index = 0
        for position, preset in enumerate(self._library):
            if preset.preset_id == self._selected_preset.preset_id:
                index = position
                break
        self._preset.setCurrentIndex(index)
        del blocker
        self._preset_changed()

    def _current_preset(self) -> DeliveryPreset:
        data = self._preset.currentData()
        for preset in self._library:
            if preset.preset_id == data:
                return preset
        return self._library[0]

    def _purpose_changed(self) -> None:
        try:
            purpose = DeliveryPurpose(self._purpose_combo.currentData())
        except ValueError:
            return
        if purpose == self._purpose:
            return
        self._purpose = purpose
        for position, preset in enumerate(self._library):
            if preset.builtin and preset.purpose is purpose:
                blocker = QSignalBlocker(self._preset)
                self._preset.setCurrentIndex(position)
                del blocker
                self._preset_changed()
                return

    def _preset_changed(self) -> None:
        preset = self._current_preset()
        self._selected_preset = preset
        self._settings = preset.settings
        self._purpose = preset.purpose
        blocker = QSignalBlocker(self._purpose_combo)
        index = self._purpose_combo.findData(preset.purpose.value)
        if index >= 0:
            self._purpose_combo.setCurrentIndex(index)
        del blocker
        blocker = QSignalBlocker(self._captions)
        index = self._captions.findData(self._settings.captions.value)
        if index >= 0:
            self._captions.setCurrentIndex(index)
        del blocker
        self._preset_delete.setEnabled(not preset.builtin)
        self._preset_name.setText(
            "" if preset.builtin else preset.name
        )
        self._preset_summary.setText(
            _translate(preset.summary) if preset.builtin else ""
        )
        self._refresh_draft_view()

    def _captions_changed(self) -> None:
        try:
            policy = DeliveryCaptionPolicy(self._captions.currentData())
        except ValueError:
            return
        self._settings = replace(self._settings, captions=policy)
        self._refresh_draft_view()

    def _range_mode_changed(self) -> None:
        explicit = self._range_explicit.isChecked()
        self._range_in.setEnabled(explicit)
        self._range_out.setEnabled(explicit)
        if explicit and self._program_end_frames is not None:
            if self._range_out.value() == 0:
                blocker = QSignalBlocker(self._range_out)
                self._range_out.setValue(self._program_end_frames)
                del blocker
        self._refresh_draft_view()

    def _range_values_changed(self) -> None:
        self._refresh_draft_view()

    def _range_label(self) -> str:
        if not self._range_explicit.isChecked():
            return _translate("Full Sequence")
        return (
            f"{_translate('Sequence In/Out')}: "
            f"{self._range_in.value()}–{self._range_out.value()}"
        )

    def _refresh_draft_view(self) -> None:
        self._range_summary.setText(self._range_label())
        files = self._expected_target_names()
        self._targets.setText(
            _translate("Delivery files: ") + ", ".join(files)
            if files
            else ""
        )
        if self._settings.captions is not DeliveryCaptionPolicy.NONE:
            self._captions.setToolTip(
                _translate(
                    "Captions use the main Caption Track of the Sequence."
                )
            )
        else:
            self._captions.setToolTip("")
        self._preset_summary.setVisible(
            not self.delivery_draft().is_custom
            and bool(self._preset_summary.text())
        )
        self._refresh_action_policy()

    def _expected_target_names(self) -> tuple[str, ...]:
        if not self._target_path:
            return ()
        from pathlib import Path

        video = Path(self._target_path)
        names = [video.name]
        if self._settings.captions.delivers_sidecar:
            names.append(f"{video.stem}.srt")
        return tuple(names)

    def _refresh_action_policy(self) -> None:
        # Start opens the target chooser itself, and Quick Export computes a
        # stable target; only an explicit queue addition needs a chosen file.
        self._check.setEnabled(True)
        self._enqueue.setEnabled(self._target_path is not None)
        self._quick_export.setEnabled(True)
        self._start.setEnabled(True)

    def delivery_draft(self) -> DeliveryDraft:
        preset = self._selected_preset
        settings = self._settings
        if settings != preset.settings:
            preset = replace(
                preset,
                preset_id="user.delivery.custom",
                name=_translate("Custom settings"),
                settings=settings,
                builtin=False,
            )
        requested_range = (
            DeliveryRange()
            if not self._range_explicit.isChecked()
            else DeliveryRange(
                DeliveryRangeScope.EXPLICIT,
                self._range_in.value(),
                self._range_out.value(),
            )
        )
        return DeliveryDraft(
            preset=preset,
            settings=settings,
            requested_range=requested_range,
            video_target_path=self._target_path,
        )

    def set_video_target(self, path: str | None) -> None:
        self._target_path = path
        self._target.setText("" if path is None else path)
        self._refresh_draft_view()

    @property
    def video_target_path(self) -> str | None:
        return self._target_path

    @property
    def selected_task_id(self) -> str | None:
        return self._selected_task_id

    # ------------------------------------------------------------------
    # Draft callbacks (only the composition may install them)
    # ------------------------------------------------------------------
    def _callbacks_or_none(self) -> _DeliveryCallbacks | None:
        return self._callbacks

    def _save_preset_clicked(self) -> None:
        if self._callbacks is not None:
            self._callbacks.save_preset(self._preset_name.text())

    def _delete_preset_clicked(self) -> None:
        if self._callbacks is not None:
            self._callbacks.delete_preset(
                self._selected_preset.preset_id
            )

    def _restore_preset_clicked(self) -> None:
        if self._callbacks is not None:
            self._callbacks.restore_preset()

    def _check_clicked(self) -> None:
        if self._callbacks is not None:
            self._callbacks.check()

    def _enqueue_clicked(self) -> None:
        if self._callbacks is not None:
            self._callbacks.enqueue()

    def _quick_export_clicked(self) -> None:
        if self._callbacks is not None:
            self._callbacks.quick_export()

    def _save_report_clicked(self) -> None:
        if self._callbacks is not None and self._selected_task_id is not None:
            self._callbacks.save_report(self._selected_task_id)

    def _reexport_clicked(self) -> None:
        if self._callbacks is not None and self._selected_task_id is not None:
            self._callbacks.reexport_task(self._selected_task_id)

    def _pause_toggled(self, paused: bool) -> None:
        if self._callbacks is not None:
            self._callbacks.set_scheduling_paused(bool(paused))

    def _redeliver_clicked(self) -> None:
        if self._callbacks is not None and self._selected_task_id is not None:
            self._callbacks.redeliver_failed(self._selected_task_id)

    def _clear_recent_clicked(self) -> None:
        if self._callbacks is not None:
            self._callbacks.clear_recent()

    def _move_selected(self, offset: int) -> None:
        if self._callbacks is not None and self._selected_task_id is not None:
            self._callbacks.move_queued(self._selected_task_id, offset)

    def _remove_selected(self) -> None:
        if self._callbacks is not None and self._selected_task_id is not None:
            self._callbacks.remove_queued(self._selected_task_id)

    def _retry_selected(self) -> None:
        if self._callbacks is not None and self._selected_task_id is not None:
            self._callbacks.retry_task(self._selected_task_id)

    def _queue_selection_changed(self) -> None:
        items = self._queue.selectedItems()
        self._selected_task_id = (
            None if not items else items[0].data(Qt.ItemDataRole.UserRole)
        )
        self._refresh_queue_actions()

    def _refresh_queue_actions(self) -> None:
        task_id = self._selected_task_id
        recoverable = (
            task_id is not None
            and self._recoverable_tasks.get(task_id) is True
        )
        self._save_report.setEnabled(task_id is not None)
        self._reexport.setEnabled(task_id is not None)
        self._redeliver.setEnabled(recoverable)
        self._queue_redeliver.setEnabled(recoverable)
        self._queue_retry.setEnabled(task_id is not None)
        self._queue_remove.setEnabled(task_id is not None)
        self._queue_up.setEnabled(task_id is not None)
        self._queue_down.setEnabled(task_id is not None)

    # ------------------------------------------------------------------
    # Product projection
    # ------------------------------------------------------------------
    def attach_cover_panel(self, panel: QWidget) -> None:
        """Place the Sequence cover editor under the delivery surface."""

        layout = self._scroll_area.widget().layout()
        layout.addWidget(panel, self._cover_row, 0, 1, 3)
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
    def task_status_text(self) -> str:
        return self._task_status.text()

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
    def summary_text(self) -> str:
        return self._summary.text()

    @property
    def blockers_text(self) -> str:
        return self._blockers.text()

    @property
    def progress_value(self) -> int:
        return self._progress.value()

    @property
    def queue_task_ids(self) -> tuple[str, ...]:
        return tuple(
            self._queue.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self._queue.count())
        )

    def _product_assert_bindable(self) -> None:
        if self._product_binding_token is not None:
            raise RuntimeError("ExportPanel already has a product adapter binding")
        if len(self._library) < 3:
            raise ValueError(
                "ExportPanel delivery presets must contain the built-ins"
            )

    def _product_command_buttons(
        self,
    ) -> tuple[QPushButton, QPushButton, QPushButton, QPushButton]:
        return self._start, self._cancel, self._retry, self._open_output

    def _product_bind(
        self,
        token: object,
        presets: tuple[DeliveryPreset, ...] | None = None,
        callbacks: _DeliveryCallbacks | None = None,
    ) -> None:
        self._product_assert_bindable()
        self._product_binding_token = token
        if presets is not None:
            if not isinstance(presets, tuple) or any(
                not isinstance(preset, DeliveryPreset) for preset in presets
            ):
                raise TypeError("presets must be a tuple of DeliveryPreset")
            self._library = presets
            self._reload_presets()
        self._callbacks = callbacks
        self._job_canvas_title.show()
        self._job_canvas.show()
        self._receipt_title.show()
        self._receipt.show()
        self._publication.show()
        self._summary_title.show()
        self._summary.show()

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
        self._callbacks = None
        self._job_canvas_title.hide()
        self._job_canvas.hide()
        self._receipt_title.hide()
        self._receipt.hide()
        self._publication.hide()
        self._summary_title.hide()
        self._summary.hide()
        for button, presentation in zip(
            self._product_command_buttons(),
            self._default_button_presentations,
        ):
            _apply_button_presentation(button, presentation)
        self._apply_control_policy(self._state)

    def _product_connect_canvas_activated(
        self,
        token: object,
        slot: object,
    ) -> None:
        self._require_product_binding(token)
        self._preset.activated.connect(slot)  # type: ignore[arg-type]

    def _product_disconnect_canvas_activated(
        self,
        token: object,
        slot: object,
    ) -> None:
        self._require_product_binding(token)
        _disconnect_signal(self._preset.activated, slot)

    def _product_set_canvas_row(self, token: object, row: int) -> None:
        self._require_product_binding(token)
        _validate_canvas_row(row)

    def _product_restore_defaults(self, token: object) -> None:
        self._require_product_binding(token)
        for position, preset in enumerate(self._library):
            if preset.builtin and preset.purpose is self._purpose:
                blocker = QSignalBlocker(self._preset)
                self._preset.setCurrentIndex(position)
                del blocker
                self._preset_changed()
                return

    def _product_select_preset(self, token: object, preset_id: str) -> None:
        self._require_product_binding(token)
        for position, preset in enumerate(self._library):
            if preset.preset_id == preset_id:
                blocker = QSignalBlocker(self._preset)
                self._preset.setCurrentIndex(position)
                del blocker
                self._preset_changed()
                return

    def _product_delivery_presets(
        self,
        token: object,
        presets: tuple[DeliveryPreset, ...],
    ) -> None:
        self._require_product_binding(token)
        if not isinstance(presets, tuple) or any(
            not isinstance(preset, DeliveryPreset) for preset in presets
        ):
            raise TypeError("presets must be a tuple of DeliveryPreset")
        selected = self._selected_preset.preset_id
        self._library = presets
        for preset in presets:
            if preset.preset_id == selected:
                self._selected_preset = preset
                break
        self._reload_presets()

    def _product_delivery_context(
        self,
        token: object,
        *,
        edit_rate_text: str,
        program_end_frames: int | None,
        has_main_captions: bool,
    ) -> None:
        self._require_product_binding(token)
        if not isinstance(edit_rate_text, str):
            raise TypeError("edit_rate_text must be a string")
        if program_end_frames is not None and (
            isinstance(program_end_frames, bool)
            or not isinstance(program_end_frames, int)
            or program_end_frames < 0
        ):
            raise ValueError(
                "program_end_frames must be a non-negative int or None"
            )
        self._edit_rate_text = edit_rate_text
        self._program_end_frames = program_end_frames
        self._has_main_captions = bool(has_main_captions)
        if self._range_out.value() == 0 and program_end_frames is not None:
            blocker = QSignalBlocker(self._range_out)
            self._range_out.setValue(program_end_frames)
            del blocker
        self._refresh_draft_view()

    def _product_delivery_summary(
        self,
        token: object,
        *,
        summary_text: str,
        blocker_text: str,
    ) -> None:
        self._require_product_binding(token)
        if not isinstance(summary_text, str):
            raise TypeError("summary_text must be a string")
        if not isinstance(blocker_text, str):
            raise TypeError("blocker_text must be a string")
        self._delivery_summary_text = summary_text
        self._blocker_text = blocker_text
        self._summary.setText(summary_text)
        self._blockers.setText(blocker_text)

    def _product_delivery_task_status(
        self,
        token: object,
        *,
        state: DeliveryTaskState | None,
        detail_text: str,
        current_task_id: str | None,
    ) -> None:
        self._require_product_binding(token)
        if state is not None and not isinstance(state, DeliveryTaskState):
            raise TypeError("state must be a DeliveryTaskState or None")
        if not isinstance(detail_text, str):
            raise TypeError("detail_text must be a string")
        if current_task_id is not None and (
            not isinstance(current_task_id, str) or not current_task_id
        ):
            raise ValueError("current_task_id must be a non-empty string or None")
        self._task_status.setText(
            _translate("No delivery task")
            if state is None
            else f"{_task_state_text(state)} {detail_text}".strip()
        )
        self._current_task_id = current_task_id

    def _product_delivery_queue(
        self,
        token: object,
        *,
        tasks: tuple[DeliveryTask, ...],
        recent: tuple[DeliverySummary, ...],
        scheduling_paused: bool,
    ) -> None:
        self._require_product_binding(token)
        if not isinstance(tasks, tuple) or any(
            not isinstance(task, DeliveryTask) for task in tasks
        ):
            raise TypeError("tasks must be a tuple of DeliveryTask")
        if not isinstance(recent, tuple) or any(
            not isinstance(summary, DeliverySummary) for summary in recent
        ):
            raise TypeError("recent must be a tuple of DeliverySummary")
        blocker = QSignalBlocker(self._queue)
        selected = self._selected_task_id
        if selected is not None and all(
            task.task_id != selected for task in tasks
        ):
            selected = None
        self._selected_task_id = selected
        self._recoverable_tasks = {
            task.task_id: task.can_redeliver_failed for task in tasks
        }
        self._queue.clear()
        for task in tasks:
            item = QListWidgetItem(self._task_item_text(task))
            item.setData(Qt.ItemDataRole.UserRole, task.task_id)
            self._queue.addItem(item)
            if task.task_id == selected:
                item.setSelected(True)
        del blocker
        blocker = QSignalBlocker(self._pause)
        self._pause.setChecked(bool(scheduling_paused))
        del blocker
        blocker = QSignalBlocker(self._recent)
        self._recent.clear()
        for summary in recent[:DELIVERY_SUMMARY_LIMIT]:
            self._recent.addItem(QListWidgetItem(self._summary_item_text(summary)))
        del blocker
        self._queue_count = len(tasks)
        self._recent_count = min(len(recent), DELIVERY_SUMMARY_LIMIT)
        if self._queue_count and not self._queue_touched:
            self._queue_expanded = True
        if self._recent_count and not self._recent_expanded_touched:
            self._recent_expanded = True
        self._refresh_section_visibility()
        self._refresh_queue_actions()

    def _queue_section_toggled(self, expanded: bool) -> None:
        self._queue_expanded = bool(expanded)
        self._queue_touched = True
        self._refresh_section_visibility()

    def _recent_section_toggled(self, expanded: bool) -> None:
        self._recent_expanded = bool(expanded)
        self._recent_expanded_touched = True
        self._refresh_section_visibility()

    def _refresh_section_visibility(self) -> None:
        """Project the two collapsible sections; a count is always visible."""

        self._queue_title.setText(
            _translate("Current session queue ({count})").format(
                count=self._queue_count
            )
            if self._queue_count
            else _translate("Current session queue")
        )
        self._recent_title.setText(
            _translate("Recent deliveries ({count})").format(
                count=self._recent_count
            )
            if self._recent_count
            else _translate("Recent deliveries")
        )
        if self._queue_title.isChecked() != self._queue_expanded:
            blocker = QSignalBlocker(self._queue_title)
            self._queue_title.setChecked(self._queue_expanded)
            del blocker
        if self._recent_title.isChecked() != self._recent_expanded:
            blocker = QSignalBlocker(self._recent_title)
            self._recent_title.setChecked(self._recent_expanded)
            del blocker
        self._queue_title.setArrowType(
            Qt.ArrowType.DownArrow
            if self._queue_expanded
            else Qt.ArrowType.RightArrow
        )
        self._recent_title.setArrowType(
            Qt.ArrowType.DownArrow
            if self._recent_expanded
            else Qt.ArrowType.RightArrow
        )
        self._queue.setVisible(self._queue_expanded)
        for widget in (
            self._queue_up,
            self._queue_down,
            self._queue_remove,
            self._queue_retry,
            self._queue_redeliver,
        ):
            widget.setVisible(self._queue_expanded)
        self._recent.setVisible(self._recent_expanded)
        self._clear_recent.setVisible(self._recent_expanded)

    def _task_item_text(self, task: DeliveryTask) -> str:
        from pathlib import Path

        request = task.request
        rate = request.summary.edit_rate
        start_frame = _frame_index(request.requested_range.start, rate)
        end_frame = _frame_index(request.requested_range.end, rate)
        range_text = (
            _translate("Full Sequence")
            if start_frame == 0
            and request.requested_range.end == request.summary.program_end
            else f"{start_frame}–{end_frame}"
        )
        files = ", ".join(
            f"{_target_kind_text(target.kind)}: "
            f"{Path(target.path).name} "
            f"({_target_state_text(target.state)})"
            for target in task.targets
        )
        return (
            f"{request.project_name} · {task.task_id} · "
            f"{_purpose_text(request.purpose)} · {range_text} · "
            f"{_task_state_text(task.state)} · {files}"
        )

    def _summary_item_text(self, summary: DeliverySummary) -> str:
        return (
            f"{summary.project_name} · {summary.preset_name} · "
            f"{summary.range_label} · {_task_state_text(summary.state)} · "
            f"{', '.join(summary.target_names)}"
        )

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
            else _translate("Verified output: %1 bytes").replace(
                "%1", str(receipt_output_size_bytes)
            )
        )

        if target is not None:
            self.set_video_target(target)
        self._progress.setValue(progress_value)
        self._progress.setFormat(f"{progress_value / 10:.1f}%")
        self._status.setText(status_text)
        self._error.setText(error_text)
        self._error.setToolTip(_error_detail_text(state))
        self._recovery.setText(recovery_text)
        self._job_canvas.setText(job_canvas_text)
        self._receipt.setText(receipt_text)
        self._publication.setText(_publication_text(state, publication))

    def _apply_control_policy(self, state: ExportState | None) -> None:
        if state is None:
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
        if active or closed:
            self._check.setEnabled(False)
            self._enqueue.setEnabled(False)
            self._quick_export.setEnabled(False)

    def _require_product_binding(self, token: object) -> None:
        if self._product_binding_token is not token:
            raise RuntimeError("ExportPanel product binding token does not match")


def _status_text(state: ExportState) -> str:
    labels = {
        ExportStatus.IDLE: _translate("No export started"),
        ExportStatus.PREFLIGHT: _translate(
            "Checking media and encoding capability…"
        ),
        ExportStatus.RUNNING: _translate(
            "Exporting the frozen program version…"
        ),
        ExportStatus.CANCELLING: _translate(
            "Cancelling cooperatively and cleaning temporary files…"
        ),
        ExportStatus.COMPLETED: _translate(
            "Export completed and the MP4 was verified"
        ),
        ExportStatus.CANCELLED: _translate(
            "Export was cancelled; no target was published"
        ),
        ExportStatus.ERROR: _translate(
            "Export failed; no target was published"
        ),
        ExportStatus.CLOSED: _translate("The export coordinator is closed"),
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
        state.error.message,
        _recovery_text(state.error),
    )


def _error_detail_text(state: ExportState) -> str:
    """Technical failure identity, kept out of the readable failure line."""

    if state.error is None:
        return ""
    return f"{state.error.code} ({state.error.phase})"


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
                _translate(
                    "Export completed, but a temporary artifact could not "
                    "be removed."
                )
            )
    elif state.status in (ExportStatus.ERROR, ExportStatus.CANCELLED):
        lines.append(
            _translate(
                "The existing target was left unchanged."
                if report.target_preserved
                else "The target may have been modified."
            )
        )
        lines.append(
            _translate(
                "The temporary output was removed."
                if report.temporary_cleaned
                else "A temporary artifact remains."
            )
        )
    for artifact in report.cleanup_failures:
        lines.append(
            _translate("Residual artifact: %1").replace("%1", artifact.path)
        )
    return "\n".join(lines)


def _frame_index(value: object, rate: object) -> int:
    from fractions import Fraction

    position = value.to_fraction() * Fraction(  # type: ignore[attr-defined]
        rate.numerator,  # type: ignore[attr-defined]
        rate.denominator,  # type: ignore[attr-defined]
    )
    return -(-position.numerator // position.denominator)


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
        return _translate(
            "Restore the source media, or restart the export from a saved "
            "project with a resolvable directory."
        )
    if code.startswith("media_binding_"):
        return _translate(
            "Re-import the media or fix the exact physical stream binding; "
            "Movix never guesses another stream."
        )
    if code == "media_changed_during_export":
        return _translate(
            "Stop changing or replacing the source media and retry once the "
            "file is stable."
        )
    if code in {
        "export_provider_unavailable",
        "export_encoder_unavailable",
        "export_muxer_unavailable",
        "export_filter_unavailable",
        "export_encoder_open_failed",
    }:
        return _translate(
            "The explicit provider is unavailable; install the supported "
            "build. The encoder is never switched automatically."
        )
    if code in {
        "export_output_validation_failed",
        "export_frame_count_mismatch",
        "export_timestamp_violation",
    }:
        return _translate(
            "Output validation failed and the target was not published; keep "
            "the diagnostics and retry."
        )
    if code == "export_target_stale":
        return _translate(
            "The target changed after its overwrite confirmation. Confirm the "
            "exact path and current state again before a new delivery."
        )
    if code.startswith("delivery_"):
        return _translate(
            "Fix the delivery settings, range, captions or target files and "
            "check again; no task was created."
        )
    if code in {
        "export_target_exists",
        "export_target_invalid",
        "export_permission_denied",
        "export_disk_full",
        "export_atomic_publish_unsupported",
    }:
        return _translate(
            "Confirm the target path, free disk space and the overwrite "
            "decision, then retry."
        )
    if code == "export_cancelled":
        return _translate(
            "Retry uses the exact frozen plan of the cancelled request."
        )
    return _translate(
        "Fix the structured problem; a failure never changes the Project, "
        "history or dirty state."
    )


__all__ = ["DeliveryDraft", "ExportPanel"]
