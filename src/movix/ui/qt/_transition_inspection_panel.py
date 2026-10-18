"""Read-only transition geometry inspector in the Workspace settings dock."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QLabel, QSpinBox, QVBoxLayout, QWidget,
)

from movix.app._transition_inspection import (
    _CutAlignment, _inspect_cross_dissolve,
)
from movix.core import Project


class _TransitionInspectionPanel(QGroupBox):
    """Project-bound estimates; never owns or commits Project content."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("transitionInspectionPanel")
        self.setTitle(self.tr("Transition handles"))
        self._project: Project | None = None
        self._signature: tuple[object, ...] | None = None
        self._selected: tuple[str, ...] = ()
        layout = QVBoxLayout(self)
        note = QLabel(self.tr(
            "Cross Dissolve estimate only. Uses declared source ranges, "
            "not verified media. No transition is added."
        ), self)
        note.setObjectName("transitionInspectionNotice")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.target = QLabel(self)
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        self.target.setWordWrap(True)
        self.target.setObjectName("transitionInspectionTarget")
        layout.addWidget(self.target)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.alignment = QComboBox(self)
        self.alignment.setObjectName("transitionInspectionAlignment")
        self.alignment.setAccessibleName(self.tr("Alignment"))
        for title, value in (
            (self.tr("Center at cut"), _CutAlignment.CENTER),
            (self.tr("Before cut"), _CutAlignment.BEFORE),
            (self.tr("After cut"), _CutAlignment.AFTER),
        ):
            self.alignment.addItem(title, value.value)
        self.duration = QSpinBox(self)
        self.duration.setObjectName("transitionInspectionDuration")
        self.duration.setAccessibleName(self.tr("Duration (frames)"))
        self.duration.setRange(1, 2_147_483_647)
        self.duration.setValue(25)
        self.duration.setKeyboardTracking(False)
        form.addRow(self.tr("Alignment"), self.alignment)
        form.addRow(self.tr("Duration (frames)"), self.duration)
        layout.addLayout(form)
        self.details = QLabel(self)
        self.details.setObjectName("transitionInspectionDetails")
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        self.status = QLabel(self)
        self.status.setObjectName("transitionInspectionStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.alignment.currentIndexChanged.connect(self._refresh)
        self.duration.valueChanged.connect(self._refresh)
        self._refresh()

    def project(
        self, project: Project, revision: int, selected: tuple[str, ...],
    ) -> None:
        signature = (project.id, project.sequence.id, revision, selected)
        if self._signature == signature:
            return
        self._signature = signature
        self._project = project
        self._selected = selected
        # A new target/revision invalidates the previous unsent numeric draft.
        self.duration.lineEdit().setText(str(self.duration.value()))
        self._refresh()

    def _refresh(self) -> None:
        self.target.clear()
        self.details.clear()
        if self._project is None:
            self.status.setText(self.tr(
                "Select a video clip or two adjacent clips."
            ))
            return
        result = _inspect_cross_dissolve(
            self._project, self._selected, self.duration.value(),
            _CutAlignment(self.alignment.currentData()),
        )
        if result.left_clip_id is not None:
            self.target.setText(f"{result.left_name} → {result.right_name}")
        if result.maximum_frames is not None:
            self.details.setText(self.tr(
                "Declared handles (frames): left %1, right %2\n"
                "Required handles (frames): left %3, right %4\n"
                "Declared duration limit: %5 frames"
            ).replace("%1", str(result.left_handle_frames))
                .replace("%2", str(result.right_handle_frames))
                .replace("%3", str(result.left_required_frames))
                .replace("%4", str(result.right_required_frames))
                .replace("%5", str(result.maximum_frames)))
        messages = {
            None: self.tr(
                "Fits declared bounds; media verification is still required."
            ),
            "select_adjacent_clips": self.tr(
                "Select a clip with a touching next clip, or two adjacent "
                "clips on the same track."
            ),
            "video_boundary_required": self.tr(
                "Both clips must contain video at the cut."
            ),
            "frame_alignment_required": self.tr(
                "The cut and video boundaries must align to Sequence frames."
            ),
            "stream_confirmation_required": self.tr(
                "Confirm both source streams before estimating handles."
            ),
            "source_duration_unknown": self.tr(
                "Source duration is unknown; a duration limit cannot be proved."
            ),
            "source_bounds_invalid": self.tr(
                "A declared source range exceeds the stream duration."
            ),
            "insufficient_handles": self.tr(
                "Exceeds declared handles or visible video. Shorten the "
                "duration or trim the clips; no frames will be repeated."
            ),
        }
        self.status.setText(messages[result.reason])
