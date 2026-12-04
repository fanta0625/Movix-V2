"""Private Assistant surface for one Edit-mode task.

Owner: ``movix.ui.qt``. This module owns one presentation surface: the review
that precedes an edit task, its phase line, its typed failure and the actions
that belong to it. It holds no workflow state, sends nothing, decodes nothing
and never writes the Project; the panel freezes the values and drives every
step.

The surface exists because one Send in Edit mode authorizes more than a chat
message: the request text, the authorized assets, - only when the user keeps
that choice checked - the low-resolution representative frames of the confirmed
analysis review, and the write of the resulting Clips into the Project. The
review therefore lists the target Sequence, the target track, the authorized
assets, the confirmed duration and audio requirements, the exact request text,
and either the full frame-analysis disclosure or an explicit statement that
this task has no visual evidence to work from. The same review states that
confirming writes the Clips, that a failure writes nothing and that one Undo
removes the whole batch.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from movix.app._ai_edit_task import (
    AiEditAudioPolicy,
    AiEditFailureStage,
    AiEditTask,
    AiEditFailure,
    AiEditTaskPhase,
)
from movix.app._ai_evidence_followup import AiRevisionReason
from movix.app._ai_voiceover import AiTranscriptSource

__all__ = ()


def _tr(source: str) -> str:
    return QCoreApplication.translate("_AssistantEditTaskView", source)


_AUDIO_LABELS: tuple[tuple[AiEditAudioPolicy, str], ...] = (
    (AiEditAudioPolicy.ORIGINAL, "Keep the original audio"),
    (AiEditAudioPolicy.SILENT, "Make the result silent"),
    (AiEditAudioPolicy.ASSISTANT, "Let the assistant choose"),
)

_REVISION_REASONS: tuple[tuple[AiRevisionReason, str], ...] = (
    (AiRevisionReason.CUT_MID_SENTENCE, "A cut lands inside a sentence"),
    (AiRevisionReason.PAUSE_TOO_SHORT, "The pause at a cut is too short"),
    (AiRevisionReason.MISSING_CONTEXT, "A cut misses needed context"),
    (AiRevisionReason.DURATION_OFF_TARGET, "The length is off the target"),
    (AiRevisionReason.USER_KEEP_OR_REMOVE, "Keep or remove a named span"),
)

_STAGE_TEXT: dict[AiEditFailureStage, str] = {
    AiEditFailureStage.SPEECH: "reading the transcript and measuring pauses",
    AiEditFailureStage.FRAMES: "frame analysis",
    AiEditFailureStage.COARSE: "coarse scan",
    AiEditFailureStage.DETAIL: "closer look",
    AiEditFailureStage.EVIDENCE: "the bounded evidence follow-up",
    AiEditFailureStage.GENERATION: "candidate generation",
    AiEditFailureStage.APPLY: "applying the candidate",
}

_PHASE_TEXT: dict[AiEditTaskPhase, str] = {
    AiEditTaskPhase.IDLE: "No edit task",
    AiEditTaskPhase.REVIEW: "Review the task before it starts",
    AiEditTaskPhase.TRANSCRIBING: (
        "Reading the transcript and measuring the take's pauses…"
    ),
    AiEditTaskPhase.ANALYZING: (
        "Analyzing the authorized representative frames…"
    ),
    AiEditTaskPhase.SCANNING: "Scanning authorized time chunks…",
    AiEditTaskPhase.INSPECTING: "Looking closer at the chosen windows…",
    AiEditTaskPhase.EVIDENCE: (
        "The assistant asked for a bounded piece of local evidence"
    ),
    AiEditTaskPhase.GENERATING: "Generating the cut plan…",
    AiEditTaskPhase.PREVIEW: (
        "Cut ready - preview it, then Apply writes it into the Timeline"
    ),
    AiEditTaskPhase.APPLYING: "Writing the Clips into the Timeline…",
    AiEditTaskPhase.APPLIED: "Written to the timeline in one undoable step",
    AiEditTaskPhase.BUDGET_EXHAUSTED: (
        "The confirmed evidence budget ended; coverage is partial"
    ),
    AiEditTaskPhase.FAILED: "The task did not complete",
    AiEditTaskPhase.CANCELLED: "The task was cancelled",
    AiEditTaskPhase.STALE: "This task no longer matches the current Project",
    AiEditTaskPhase.TARGET_CHANGED: (
        "The AI service this task was confirmed for changed"
    ),
}


def edit_task_phase_text(phase: AiEditTaskPhase) -> str:
    """One honest phase line: a real step, never a fabricated percentage."""

    if not isinstance(phase, AiEditTaskPhase):
        raise TypeError("phase must be an AiEditTaskPhase")
    return _tr(_PHASE_TEXT[phase])


def edit_task_stage_text(stage: AiEditFailureStage) -> str:
    if not isinstance(stage, AiEditFailureStage):
        raise TypeError("stage must be an AiEditFailureStage")
    return _tr(_STAGE_TEXT[stage])


class _AssistantEditTaskView(QWidget):
    """One review, phase and recovery surface for the Edit-mode task."""

    start_requested = Signal()
    cancel_requested = Signal()
    retry_requested = Signal()
    regenerate_requested = Signal()
    suggest_requested = Signal()
    requirements_changed = Signal()
    transcript_choose_requested = Signal()
    #: The user asked to install the pinned speech model the review named.
    transcript_model_requested = Signal(str)
    evidence_allow_requested = Signal()
    evidence_refuse_requested = Signal()
    revision_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-assistant-task")
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.title = QLabel(self.tr("Edit task (not started)"), self)
        self.title.setObjectName("movix-assistant-task-title")
        self.title.setWordWrap(True)
        self.summary = QLabel("", self)
        self.summary.setObjectName("movix-assistant-task-summary")
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        # The running task's three real steps, so progress is a place in a
        # sequence instead of a sentence that replaces the last one.
        self.stepper = QWidget(self)
        self.stepper.setObjectName("movix-assistant-task-stepper")
        step_row = QHBoxLayout(self.stepper)
        step_row.setContentsMargins(0, 0, 0, 0)
        step_row.setSpacing(4)
        self._step_labels: dict[str, QLabel] = {}
        for index, (key, text) in enumerate(
            (
                ("analyze", self.tr("Analyze")),
                ("generate", self.tr("Generate")),
                ("apply", self.tr("Apply")),
            )
        ):
            if index:
                arrow = QLabel("›", self.stepper)
                arrow.setObjectName("movix-assistant-task-step-arrow")
                step_row.addWidget(arrow)
            label = QLabel(text, self.stepper)
            label.setObjectName(f"movix-assistant-task-step-{key}")
            label.setProperty("movixStep", "pending")
            step_row.addWidget(label)
            self._step_labels[key] = label
        step_row.addStretch(1)
        self.stepper.setVisible(False)

        # The two reviewable requirements that change the result. They are
        # editable only while the review is open; afterwards the frozen values
        # are displayed and a new task is the only way to change them.
        self.controls = QWidget(self)
        self.controls.setObjectName("movix-assistant-task-requirements")
        grid = QGridLayout(self.controls)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self.duration_label = QLabel(self.tr("Target length (s)"), self.controls)
        self.duration_label.setObjectName("movix-assistant-task-duration-label")
        self.duration_edit = QLineEdit(self.controls)
        self.duration_edit.setObjectName("movix-assistant-task-duration")
        self.duration_edit.setAccessibleName(self.tr("Target length in seconds"))
        self.duration_edit.setPlaceholderText(
            self.tr("Assistant decides")
        )
        self.duration_edit.setToolTip(
            self.tr(
                "Leave empty to let the assistant choose a length from the "
                "authorized material. A value here is sent as a requirement."
            )
        )
        self.audio_label = QLabel(self.tr("Audio"), self.controls)
        self.audio_label.setObjectName("movix-assistant-task-audio-label")
        self.audio_combo = QComboBox(self.controls)
        self.audio_combo.setObjectName("movix-assistant-task-audio")
        self.audio_combo.setAccessibleName(self.tr("Audio requirement"))
        for policy, source in _AUDIO_LABELS:
            self.audio_combo.addItem(_tr(source), policy.value)
        self.longform_check = QCheckBox(
            self.tr("Scan long videos in bounded chunks"), self.controls
        )
        self.longform_check.setObjectName("movix-assistant-task-longform")
        self.longform_check.setToolTip(
            self.tr(
                "Coarse-scan the authorized source time in bounded chunks, "
                "then automatically inspect a bounded number of promising "
                "windows before generating the cut. The confirmed budget is "
                "shown in the summary."
            )
        )
        self.transcript_label = QLabel(
            self.tr("Transcript"), self.controls
        )
        self.transcript_label.setObjectName(
            "movix-assistant-task-transcript-label"
        )
        # The two transcript sources of a fine cut. The path row belongs to a
        # user-supplied SRT file; the model row belongs to on-device
        # transcription, which has no file at all.
        self.transcript_source_combo = QComboBox(self.controls)
        self.transcript_source_combo.setObjectName(
            "movix-assistant-task-transcript-source"
        )
        self.transcript_source_combo.setAccessibleName(
            self.tr("Where the timed transcript comes from")
        )
        self.transcript_source_combo.addItem(
            self.tr("Import SRT"), AiTranscriptSource.SRT_FILE.value
        )
        self.transcript_source_combo.addItem(
            self.tr("Transcribe on this machine"),
            AiTranscriptSource.LOCAL_ASR.value,
        )
        self.transcript_source_combo.setToolTip(
            self.tr(
                "A fine cut of one spoken take needs timed text. Import a "
                "SubRip file you already have, or transcribe the take on this "
                "machine. The two sources produce the same evidence; only the "
                "wording's origin differs."
            )
        )
        self.transcript_model_label = QLabel("", self.controls)
        self.transcript_model_label.setObjectName(
            "movix-assistant-task-transcript-model"
        )
        self.transcript_model_label.setWordWrap(True)
        self.transcript_model_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.transcript_model_button = QPushButton(
            self.tr("Download model"), self.controls
        )
        self.transcript_model_button.setObjectName(
            "movix-assistant-task-transcript-model-download"
        )
        self.transcript_model_button.setToolTip(
            self.tr(
                "Download the pinned model once, verify every file and keep it "
                "on this device. After that, transcription runs offline."
            )
        )
        self.transcript_model_button.clicked.connect(
            self._on_transcript_model_requested
        )
        self.transcript_edit = QLineEdit(self.controls)
        self.transcript_edit.setObjectName("movix-assistant-task-transcript")
        self.transcript_edit.setAccessibleName(
            self.tr("Timed transcript file of the take")
        )
        self.transcript_edit.setPlaceholderText(
            self.tr("Optional: paste the path of a timed .srt transcript")
        )
        self.transcript_edit.setToolTip(
            self.tr(
                "A fine cut of one spoken take needs a timed transcript. "
                "Movix reads this one local file; it is never uploaded, and "
                "no speech recognition runs. The text and the pauses Movix "
                "measures locally are what the request carries."
            )
        )
        self.transcript_browse = QPushButton(self.tr("Browse…"), self.controls)
        self.transcript_browse.setObjectName(
            "movix-assistant-task-transcript-browse"
        )
        self.transcript_browse.setToolTip(
            self.tr("Choose the timed transcript file to read")
        )
        self.transcript_browse.clicked.connect(
            self.transcript_choose_requested.emit
        )
        self.transcript_note = QLabel("", self.controls)
        self.transcript_note.setObjectName(
            "movix-assistant-task-transcript-note"
        )
        self.transcript_note.setWordWrap(True)
        self.analysis_check = QCheckBox(
            self.tr("Analyze representative frames first"), self.controls
        )
        self.analysis_check.setObjectName("movix-assistant-task-frames")
        self.analysis_check.setToolTip(
            self.tr(
                "This step uploads low-resolution representative pictures to "
                "the configured image model. Unchecking it keeps the task "
                "metadata-only, with no visual evidence."
            )
        )
        grid.addWidget(self.duration_label, 0, 0)
        grid.addWidget(self.duration_edit, 0, 1)
        grid.addWidget(self.audio_label, 1, 0)
        grid.addWidget(self.audio_combo, 1, 1)
        grid.addWidget(self.longform_check, 2, 0, 1, 2)
        grid.addWidget(self.transcript_label, 3, 0)
        grid.addWidget(self.transcript_source_combo, 3, 1)
        transcript_row = QHBoxLayout()
        transcript_row.setContentsMargins(0, 0, 0, 0)
        transcript_row.setSpacing(4)
        transcript_row.addWidget(self.transcript_edit, 1)
        transcript_row.addWidget(self.transcript_browse, 0)
        self.transcript_row = QWidget(self.controls)
        self.transcript_row.setObjectName("movix-assistant-task-transcript-row")
        self.transcript_row.setLayout(transcript_row)
        grid.addWidget(self.transcript_row, 4, 1)
        model_row = QHBoxLayout()
        model_row.setContentsMargins(0, 0, 0, 0)
        model_row.setSpacing(4)
        model_row.addWidget(self.transcript_model_label, 1)
        model_row.addWidget(self.transcript_model_button, 0)
        self.transcript_model_row = QWidget(self.controls)
        self.transcript_model_row.setObjectName(
            "movix-assistant-task-transcript-model-row"
        )
        self.transcript_model_row.setLayout(model_row)
        grid.addWidget(self.transcript_model_row, 4, 1)
        grid.addWidget(self.transcript_note, 5, 0, 1, 2)
        grid.addWidget(self.analysis_check, 6, 0, 1, 2)
        # One bounded evidence follow-up round: the exact category, range and
        # destination are shown, and a new data category needs this user action.
        self.evidence_box = QWidget(self)
        self.evidence_box.setObjectName("movix-assistant-task-evidence")
        evidence_layout = QVBoxLayout(self.evidence_box)
        evidence_layout.setContentsMargins(0, 0, 0, 0)
        evidence_layout.setSpacing(4)
        self.evidence_text = QLabel("", self.evidence_box)
        self.evidence_text.setObjectName("movix-assistant-task-evidence-text")
        self.evidence_text.setWordWrap(True)
        self.evidence_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        evidence_buttons = QHBoxLayout()
        evidence_buttons.setContentsMargins(0, 0, 0, 0)
        evidence_buttons.setSpacing(6)
        self.evidence_allow_button = QPushButton(
            self.tr("Allow this data and continue"), self.evidence_box
        )
        self.evidence_allow_button.setProperty("movixAction", "primary")
        self.evidence_allow_button.setObjectName(
            "movix-assistant-task-evidence-allow"
        )
        self.evidence_allow_button.clicked.connect(
            self.evidence_allow_requested.emit
        )
        self.evidence_refuse_button = QPushButton(
            self.tr("Continue without the new data"), self.evidence_box
        )
        self.evidence_refuse_button.setObjectName(
            "movix-assistant-task-evidence-refuse"
        )
        self.evidence_refuse_button.clicked.connect(
            self.evidence_refuse_requested.emit
        )
        for widget in (
            self.evidence_allow_button,
            self.evidence_refuse_button,
        ):
            widget.setMinimumHeight(26)
            evidence_buttons.addWidget(widget)
        evidence_buttons.addStretch(1)
        evidence_layout.addWidget(self.evidence_text)
        evidence_layout.addLayout(evidence_buttons)
        self.evidence_box.setVisible(False)
        # One capped revision of the candidate the user is previewing. Only the
        # closed reasons below exist; the number of revisions is bounded by the
        # app owner, not by this surface.
        self.revision_box = QWidget(self)
        self.revision_box.setObjectName("movix-assistant-task-revision")
        revision_layout = QGridLayout(self.revision_box)
        revision_layout.setContentsMargins(0, 0, 0, 0)
        revision_layout.setHorizontalSpacing(8)
        revision_layout.setVerticalSpacing(4)
        self.revision_label = QLabel(
            self.tr("Revise this candidate for"), self.revision_box
        )
        self.revision_label.setObjectName(
            "movix-assistant-task-revision-label"
        )
        self.revision_combo = QComboBox(self.revision_box)
        self.revision_combo.setObjectName("movix-assistant-task-revision-reason")
        self.revision_combo.setAccessibleName(
            self.tr("Reason for revising the candidate")
        )
        for reason, source in _REVISION_REASONS:
            self.revision_combo.addItem(_tr(source), reason.value)
        self.revision_note = QLineEdit(self.revision_box)
        self.revision_note.setObjectName("movix-assistant-task-revision-note")
        self.revision_note.setAccessibleName(
            self.tr("What to keep or remove")
        )
        self.revision_note.setPlaceholderText(
            self.tr("Optional: the span to keep or remove")
        )
        self.revision_button = QPushButton(
            self.tr("Revise candidate"), self.revision_box
        )
        self.revision_button.setObjectName("movix-assistant-task-revise")
        self.revision_button.setMinimumHeight(26)
        self.revision_button.clicked.connect(self.revision_requested.emit)
        revision_layout.addWidget(self.revision_label, 0, 0)
        revision_layout.addWidget(self.revision_combo, 0, 1)
        revision_layout.addWidget(self.revision_note, 1, 0, 1, 2)
        revision_layout.addWidget(self.revision_button, 1, 2)
        self.revision_box.setVisible(False)
        self.state = QLabel("", self)
        self.state.setObjectName("movix-assistant-task-status")
        self.state.setWordWrap(True)
        self.state.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        self.start_button = QPushButton(self.tr("Generate and apply"), self)
        self.start_button.setProperty("movixAction", "primary")
        self.start_button.setObjectName("movix-assistant-task-start")
        self.start_button.setToolTip(
            self.tr(
                "Generate the cut and write the resulting Clips into this "
                "Project in one undoable step."
            )
        )
        self.start_button.clicked.connect(self.start_requested.emit)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.cancel_button.setObjectName("movix-assistant-task-cancel")
        self.cancel_button.clicked.connect(self.cancel_requested.emit)
        self.retry_button = QPushButton(self.tr("Retry step"), self)
        self.retry_button.setObjectName("movix-assistant-task-retry")
        self.retry_button.clicked.connect(self.retry_requested.emit)
        self.regenerate_button = QPushButton(self.tr("Start over"), self)
        self.regenerate_button.setObjectName("movix-assistant-task-regenerate")
        self.regenerate_button.clicked.connect(self.regenerate_requested.emit)
        self.suggest_button = QPushButton(
            self.tr("Suggest timeline edits instead"), self
        )
        self.suggest_button.setObjectName("movix-assistant-task-suggest")
        self.suggest_button.clicked.connect(self.suggest_requested.emit)
        for widget in (
            self.start_button,
            self.cancel_button,
            self.retry_button,
            self.regenerate_button,
            self.suggest_button,
        ):
            widget.setMinimumHeight(26)
            buttons.addWidget(widget)
        buttons.addStretch(1)
        layout.addWidget(self.title)
        layout.addWidget(self.summary)
        layout.addWidget(self.stepper)
        layout.addWidget(self.controls)
        layout.addWidget(self.state)
        layout.addWidget(self.evidence_box)
        layout.addWidget(self.revision_box)
        layout.addLayout(buttons)
        self.longform_check.toggled.connect(self._on_requirement_changed)
        self.duration_edit.textEdited.connect(self._on_requirement_changed)
        self.audio_combo.currentIndexChanged.connect(
            self._on_requirement_changed
        )
        self.analysis_check.toggled.connect(self._on_requirement_changed)
        self.transcript_edit.textEdited.connect(self._on_requirement_changed)
        self.transcript_source_combo.currentIndexChanged.connect(
            self._on_requirement_changed
        )
        self.setVisible(False)

    # -- values --------------------------------------------------------------

    def duration_text(self) -> str:
        return self.duration_edit.text().strip()

    def audio_policy(self) -> AiEditAudioPolicy:
        value = self.audio_combo.currentData()
        try:
            return AiEditAudioPolicy(value)
        except ValueError:  # pragma: no cover - closed combo above
            return AiEditAudioPolicy.ORIGINAL

    def analysis_checked(self) -> bool:
        return self.analysis_check.isChecked()

    def longform_checked(self) -> bool:
        return self.longform_check.isChecked()

    def transcript_text(self) -> str:
        return self.transcript_edit.text().strip()

    def transcript_source(self) -> str:
        """The transcript source the review would use, as a closed token."""

        value = self.transcript_source_combo.currentData()
        return value if isinstance(value, str) else "srt_file"

    def set_transcript_source(self, source: str) -> None:
        index = self.transcript_source_combo.findData(source)
        if index < 0 or index == self.transcript_source_combo.currentIndex():
            return
        self._updating = True
        try:
            self.transcript_source_combo.setCurrentIndex(index)
        finally:
            self._updating = False

    def show_transcript_source(self, source: str) -> None:
        """Switch the review between the SRT row and the model row."""

        self._show_transcript_rows(
            available=self.transcript_label.isVisible(),
            local=source == "local_asr",
        )

    def _on_transcript_model_requested(self) -> None:
        model_id = self.transcript_model_button.property("movixModelId")
        self.transcript_model_requested.emit(
            model_id if isinstance(model_id, str) else ""
        )

    def _show_transcript_rows(
        self,
        *,
        available: bool,
        local: bool,
    ) -> None:
        """Show one transcript source's own row, and only that one."""

        self.transcript_label.setVisible(available)
        self.transcript_source_combo.setVisible(available)
        self.transcript_row.setVisible(available and not local)
        self.transcript_model_row.setVisible(available and local)

    def set_duration_text(self, text: str) -> None:
        if self.duration_edit.text() == text:
            return
        self._updating = True
        try:
            self.duration_edit.setText(text)
        finally:
            self._updating = False

    def show_review(
        self,
        task: AiEditTask,
        *,
        summary: str,
        can_start: bool,
        analysis_available: bool,
        note: str = "",
        longform_available: bool = False,
        longform_selected: bool = False,
        transcript_available: bool = False,
        transcript_note: str = "",
        transcript_model_text: str = "",
        transcript_model_action: str = "",
        transcript_model_id: str = "",
        transcript_model_enabled: bool = False,
    ) -> None:
        """Show exactly what starting the task would send."""

        self.setVisible(True)
        self.stepper.setVisible(False)
        self._show_transcript_rows(
            available=transcript_available,
            local=self.transcript_source() == "local_asr",
        )
        self.transcript_note.setVisible(
            transcript_available or bool(transcript_note)
        )
        self.transcript_note.setText(transcript_note)
        self.transcript_model_label.setText(transcript_model_text)
        self.transcript_model_button.setText(transcript_model_action)
        self.transcript_model_button.setProperty(
            "movixModelId", transcript_model_id
        )
        self.transcript_model_button.setEnabled(
            transcript_available
            and transcript_model_enabled
            and bool(transcript_model_action)
        )
        self.title.setText(self.tr("Edit task (not started)"))
        self.summary.setText(summary)
        self.controls.setVisible(True)
        self.evidence_box.setVisible(False)
        self.revision_box.setVisible(False)
        self._set_controls_enabled(True)
        self.longform_check.setVisible(longform_available)
        self.longform_check.setEnabled(longform_available)
        self.analysis_check.setText(
            self.tr("Analyze representative frames first")
            if analysis_available
            else self.tr(
                "Analyze representative frames first (unavailable: metadata "
                "only)"
            )
        )
        self.analysis_check.setEnabled(analysis_available)
        if longform_available and self.longform_check.isChecked():
            # One authorization strategy: a long-form scan owns its frames.
            self._updating = True
            try:
                self.analysis_check.setChecked(False)
            finally:
                self._updating = False
        if not analysis_available and self.analysis_check.isChecked():
            self._updating = True
            try:
                self.analysis_check.setChecked(False)
            finally:
                self._updating = False
        self.state.setText(
            "\n".join(
                part
                for part in (
                    note,
                    edit_task_phase_text(AiEditTaskPhase.REVIEW),
                    self.tr(
                        "Nothing sent yet. Confirming scans in bounded "
                        "batches, generates the cut and writes the Clips; "
                        "Stop ends it but the provider may still bill."
                    )
                    if longform_selected
                    else self.tr(
                        "Nothing sent yet. Confirming generates the cut, "
                        "writes the Clips and uploads the listed stills."
                    )
                    if analysis_available
                    else self.tr(
                        "Nothing sent yet. Confirming generates the cut from "
                        "metadata only and writes the Clips."
                    ),
                    self.tr(
                        "Failure writes nothing; success is one Undo away."
                    ),
                )
                if part
            )
        )
        self.start_button.setText(self.tr("Generate and apply"))
        self.start_button.setVisible(True)
        self.start_button.setEnabled(can_start)
        self.cancel_button.setText(self.tr("Cancel"))
        self.cancel_button.setVisible(True)
        self.cancel_button.setEnabled(True)
        self.retry_button.setVisible(False)
        self.regenerate_button.setVisible(False)
        self.suggest_button.setVisible(False)

    def revision_reasons(self) -> tuple[AiRevisionReason, ...]:
        value = self.revision_combo.currentData()
        try:
            return (AiRevisionReason(value),)
        except ValueError:  # pragma: no cover - closed combo above
            return ()

    def revision_note_text(self) -> str:
        return self.revision_note.text().strip()

    def show_evidence(
        self,
        *,
        summary: str,
        disclosure: str,
        note: str,
        can_act: bool,
    ) -> None:
        """Show exactly the extra local evidence a round would read and send."""

        self.setVisible(True)
        self.title.setText(self.tr("Edit task (needs one more authorization)"))
        self.summary.setText(summary)
        self.controls.setVisible(True)
        self._set_controls_enabled(False)
        self._show_transcript_rows(available=False, local=False)
        self.revision_box.setVisible(False)
        self.evidence_box.setVisible(True)
        self.evidence_text.setText(
            chr(10).join(
                part for part in (disclosure, note) if part
            )
        )
        self.stepper.setVisible(False)
        self.evidence_allow_button.setVisible(True)
        self.evidence_allow_button.setEnabled(can_act)
        self.evidence_refuse_button.setVisible(True)
        self.evidence_refuse_button.setEnabled(can_act)
        self.state.setText(
            chr(10).join(
                part
                for part in (
                    edit_task_phase_text(AiEditTaskPhase.EVIDENCE),
                    self.tr(
                        "Nothing has been read or sent for this round yet and "
                        "the Project is unchanged. Declining the new data "
                        "category does not fail the task: the assistant "
                        "continues with the evidence it already has and must "
                        "report the gap."
                    ),
                )
                if part
            )
        )
        self.start_button.setVisible(False)
        self.cancel_button.setText(self.tr("Stop"))
        self.cancel_button.setVisible(True)
        self.cancel_button.setEnabled(True)
        self.retry_button.setVisible(False)
        self.regenerate_button.setVisible(False)
        self.suggest_button.setVisible(False)

    def show_revision_actions(
        self,
        *,
        summary: str,
        note: str,
        can_revise: bool,
    ) -> None:
        """Offer the closed, capped revision of the previewed candidate."""

        self.setVisible(True)
        self.title.setText(self.tr("Edit task (candidate ready)"))
        self.summary.setText(summary)
        self.controls.setVisible(True)
        self._set_controls_enabled(False)
        self._show_transcript_rows(available=False, local=False)
        self.evidence_box.setVisible(False)
        self.stepper.setVisible(False)
        self.revision_box.setVisible(True)
        self.revision_button.setEnabled(can_revise)
        self.state.setText(
            chr(10).join(
                part
                for part in (
                    edit_task_phase_text(AiEditTaskPhase.PREVIEW),
                    note,
                    self.tr(
                        "A revision re-generates the candidate from the same "
                        "authorized evidence and shows it again; it never "
                        "writes the Project. Apply is still the only write."
                    ),
                )
                if part
            )
        )
        self.start_button.setVisible(False)
        self.cancel_button.setText(self.tr("Stop"))
        self.cancel_button.setVisible(True)
        self.cancel_button.setEnabled(True)
        self.retry_button.setVisible(False)
        self.regenerate_button.setVisible(False)
        self.suggest_button.setVisible(False)

    def set_stage(self, phase: AiEditTaskPhase) -> None:
        """Mark the running task's real step; hide the row otherwise."""

        active = {
            AiEditTaskPhase.TRANSCRIBING: "analyze",
            AiEditTaskPhase.ANALYZING: "analyze",
            AiEditTaskPhase.EVIDENCE: "analyze",
            AiEditTaskPhase.GENERATING: "generate",
            AiEditTaskPhase.APPLYING: "apply",
            AiEditTaskPhase.APPLIED: "apply",
        }.get(phase)
        self.stepper.setVisible(active is not None)
        if active is None:
            return
        order = ("analyze", "generate", "apply")
        reached = order.index(active)
        for index, key in enumerate(order):
            state = "done" if index < reached else (
                "active" if index == reached else "pending"
            )
            label = self._step_labels[key]
            if label.property("movixStep") != state:
                label.setProperty("movixStep", state)
                label.style().unpolish(label)
                label.style().polish(label)

    def show_progress(
        self,
        phase: AiEditTaskPhase,
        *,
        summary: str,
        note: str = "",
    ) -> None:
        self.setVisible(True)
        self.title.setText(self.tr("Edit task (running)"))
        self.summary.setText(summary)
        self.controls.setVisible(True)
        self._set_controls_enabled(False)
        self._show_transcript_rows(available=False, local=False)
        self.state.setText(
            "\n".join(
                part
                for part in (note, edit_task_phase_text(phase))
                if part
            )
        )
        self.evidence_box.setVisible(False)
        self.revision_box.setVisible(False)
        self.set_stage(phase)
        self.start_button.setVisible(False)
        # The one withdrawal stays reachable while a step runs: a user must be
        # able to stop before the Clips are written.
        self.cancel_button.setText(self.tr("Stop"))
        self.cancel_button.setVisible(True)
        self.cancel_button.setEnabled(True)
        self.retry_button.setVisible(False)
        self.regenerate_button.setVisible(False)
        self.suggest_button.setVisible(False)

    def show_failure(
        self,
        phase: AiEditTaskPhase,
        failure: AiEditFailure | None,
        *,
        summary: str,
        code_text: str,
        detail: str = "",
        retry_available: bool,
        can_retry: bool,
        transcript_available: bool = False,
        transcript_note: str = "",
        transcript_model_text: str = "",
        transcript_model_action: str = "",
        transcript_model_id: str = "",
        transcript_model_enabled: bool = False,
    ) -> None:
        self.setVisible(True)
        self.stepper.setVisible(False)
        self.title.setText(self.tr("Edit task not completed"))
        self.summary.setText(summary)
        self.controls.setVisible(True)
        self._set_controls_enabled(False)
        self._show_transcript_rows(available=False, local=False)
        lines = [edit_task_phase_text(phase)]
        if failure is not None:
            lines.append(
                self.tr("Step that failed: {step}").format(
                    step=edit_task_stage_text(failure.stage)
                )
            )
        if code_text:
            lines.append(code_text)
        if detail:
            lines.append(detail)
        if failure is not None and failure.stage is AiEditFailureStage.FRAMES:
            lines.append(
                self.tr(
                    "No candidate was generated: a failed or cancelled frame "
                    "analysis never continues into generation."
                )
            )
        elif failure is not None and failure.stage in {
            AiEditFailureStage.COARSE,
            AiEditFailureStage.DETAIL,
        }:
            lines.append(
                self.tr(
                    "Successful batches are kept. Retry repeats only the "
                    "failed batch with the same frozen inputs and budget."
                )
            )
        elif (
            failure is not None
            and failure.stage is AiEditFailureStage.GENERATION
        ):
            lines.append(
                self.tr(
                    "A valid frame analysis, if the task had one, is kept; "
                    "Retry repeats only the generation request."
                )
            )
        if transcript_available:
            # A failed evidence step keeps the two transcript sources on
            # screen: a take whose transcript cannot be read or recognized must
            # still offer the user's own SRT as the way forward.
            self._show_transcript_rows(
                available=True,
                local=self.transcript_source() == "local_asr",
            )
            self.transcript_note.setVisible(True)
            self.transcript_note.setText(transcript_note)
            self.transcript_model_label.setText(transcript_model_text)
            self.transcript_model_button.setText(transcript_model_action)
            self.transcript_model_button.setProperty(
                "movixModelId", transcript_model_id
            )
            self.transcript_model_button.setEnabled(
                transcript_model_enabled and bool(transcript_model_action)
            )
        self.state.setText("\n".join(lines))
        self.evidence_box.setVisible(False)
        self.revision_box.setVisible(False)
        self.start_button.setVisible(False)
        self.cancel_button.setVisible(False)
        self.retry_button.setVisible(retry_available)
        self.retry_button.setEnabled(retry_available and can_retry)
        self.regenerate_button.setVisible(True)
        self.regenerate_button.setEnabled(can_retry)
        self.suggest_button.setVisible(False)

    def show_result(
        self,
        phase: AiEditTaskPhase,
        *,
        summary: str,
        note: str = "",
        can_regenerate: bool = False,
        can_suggest: bool = False,
        applied_summary: str = "",
    ) -> None:
        """A settled phase: applied, cancelled, stale or a changed target."""

        self.setVisible(True)
        self.stepper.setVisible(False)
        self.title.setText(
            self.tr("Edit task (applied)")
            if phase is AiEditTaskPhase.APPLIED
            else self.tr("Edit task")
        )
        self.summary.setText(summary)
        self.controls.setVisible(True)
        self._set_controls_enabled(False)
        self._show_transcript_rows(available=False, local=False)
        lines = [part for part in (note, edit_task_phase_text(phase)) if part]
        if phase is AiEditTaskPhase.APPLIED:
            if applied_summary:
                lines.append(applied_summary)
            lines.append(
                self.tr(
                    "Written to the Timeline. One Undo removes the whole "
                    "batch; this task keeps no second copy of the timeline."
                )
            )
        elif phase is AiEditTaskPhase.STALE:
            lines.append(
                self.tr(
                    "The Project changed after this task was frozen. Generate "
                    "a new task from the current Project; this one is never "
                    "rebased onto it."
                )
            )
        elif phase is AiEditTaskPhase.CANCELLED:
            lines.append(
                self.tr(
                    "Late results of this task are discarded. Start a new task "
                    "to try again."
                )
            )
        elif phase is AiEditTaskPhase.BUDGET_EXHAUSTED:
            lines.append(
                self.tr(
                    "No further pictures will be uploaded and no unchecked "
                    "interval is presented as watched. The reported coverage "
                    "is the real coverage; start a new task with a larger "
                    "confirmed budget to continue."
                )
            )
        elif phase is AiEditTaskPhase.TARGET_CHANGED:
            lines.append(
                self.tr(
                    "The provider, endpoint or model changed after this task "
                    "was confirmed. Nothing of the confirmed request was sent "
                    "to the new destination; review a new task to use it."
                )
            )
        self.state.setText("\n".join(lines))
        self.evidence_box.setVisible(False)
        self.revision_box.setVisible(False)
        self.start_button.setVisible(False)
        self.cancel_button.setVisible(False)
        self.retry_button.setVisible(False)
        self.regenerate_button.setVisible(
            phase
            in {
                AiEditTaskPhase.APPLIED,
                AiEditTaskPhase.CANCELLED,
                AiEditTaskPhase.STALE,
                AiEditTaskPhase.TARGET_CHANGED,
                AiEditTaskPhase.BUDGET_EXHAUSTED,
            }
        )
        self.regenerate_button.setEnabled(can_regenerate)
        self.suggest_button.setVisible(can_suggest)

    def show_refusal(self, *, state: str, can_suggest: bool) -> None:
        """The task never started; the reason and the alternative are visible."""

        self.setVisible(True)
        self.title.setText(self.tr("Edit task (not started)"))
        self.summary.setText("")
        self.controls.setVisible(False)
        self.stepper.setVisible(False)
        self.state.setText(state)
        self.evidence_box.setVisible(False)
        self.revision_box.setVisible(False)
        self.start_button.setVisible(False)
        self.cancel_button.setVisible(False)
        self.retry_button.setVisible(False)
        self.regenerate_button.setVisible(False)
        self.suggest_button.setVisible(can_suggest)
        self.suggest_button.setEnabled(can_suggest)

    def hide_surface(self) -> None:
        self.setVisible(False)

    # -- internals -----------------------------------------------------------

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.duration_edit.setEnabled(enabled)
        self.audio_combo.setEnabled(enabled)
        self.analysis_check.setEnabled(enabled)
        self.longform_check.setEnabled(
            enabled and self.longform_check.isVisible()
        )

    def _on_requirement_changed(self, *_args: object) -> None:
        if self._updating:
            return
        if (
            self.sender() is self.longform_check
            and self.longform_check.isChecked()
            and self.analysis_check.isChecked()
        ):
            self._updating = True
            try:
                self.analysis_check.setChecked(False)
            finally:
                self._updating = False
        self.requirements_changed.emit()
