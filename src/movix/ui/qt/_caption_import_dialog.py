"""Isolated SRT import candidate review dialog.

Owner: movix.ui.qt. The dialog is a view over one ``CaptionImportCandidate``
owned by movix.app: it can correct text and exact program frames, remove a
problem cue or cancel, and it can only request a commit while the candidate is
complete, valid and fresh. It never writes the Project, history or dirty.
"""

from __future__ import annotations

from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from movix.app import (
    CaptionImportCandidate,
    CaptionImportCue,
    CaptionImportDiagnosticCode,
)
from movix.core import FrameRate, Time

__all__: list[str] = []

_DIAGNOSTIC_LABEL: dict[CaptionImportDiagnosticCode, str] = {
    CaptionImportDiagnosticCode.FILE_UNREADABLE: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The file could not be read"
    ),
    CaptionImportDiagnosticCode.FILE_TOO_LARGE: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The file is too large"
    ),
    CaptionImportDiagnosticCode.ENCODING_UNSUPPORTED: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The text encoding is not supported"
    ),
    CaptionImportDiagnosticCode.MALFORMED_BLOCK: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The file has no SRT block"
    ),
    CaptionImportDiagnosticCode.MISSING_TIMECODE: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The block has no timecode"
    ),
    CaptionImportDiagnosticCode.INVALID_TIMECODE: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The timecode cannot be interpreted"
    ),
    CaptionImportDiagnosticCode.REVERSED_TIME: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The range is reversed"
    ),
    CaptionImportDiagnosticCode.ZERO_DURATION: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The range is empty"
    ),
    CaptionImportDiagnosticCode.EMPTY_TEXT: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The cue has no text"
    ),
    CaptionImportDiagnosticCode.TEXT_TOO_LONG: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The text is too long"
    ),
    CaptionImportDiagnosticCode.INDEX_OUT_OF_ORDER: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog", "The sequence number is out of order"
    ),
    CaptionImportDiagnosticCode.OVERLAP_CANDIDATE: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog",
        "The cue overlaps another candidate cue",
    ),
    CaptionImportDiagnosticCode.OVERLAP_EXISTING: QT_TRANSLATE_NOOP(
        "_CaptionImportDialog",
        "The cue overlaps an existing cue on the target track",
    ),
}
"""English source text of each diagnostic, translated through ``self.tr``."""


def _frame_index(at: Time, edit_rate: FrameRate) -> int:
    from fractions import Fraction

    position = at.to_fraction() * Fraction(
        edit_rate.numerator, edit_rate.denominator
    )
    return position.numerator // position.denominator


def _cue_row(cue: CaptionImportCue, edit_rate: FrameRate) -> str:
    if cue.start is None or cue.duration is None:
        canonical = "not convertible"
    else:
        canonical = (
            f"{_frame_index(cue.start, edit_rate)}"
            f"\u2192{_frame_index(cue.start + cue.duration, edit_rate)} f"
        )
    original = (
        "?" if cue.original_start_ms is None
        else f"{cue.original_start_ms}\u2013{cue.original_end_ms} ms"
    )
    text = " ".join(cue.text.splitlines())
    if len(text) > 40:
        text = text[:39] + "\u2026"
    marker = "" if cue.is_valid else " \u26a0"
    return f"{cue.index:>3}  {original}  {canonical}  {text}{marker}"


class _CaptionImportDialog(QDialog):
    """Review, correct and commit one SRT import candidate."""

    commit_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("captionImportDialog")
        self.setWindowTitle(self.tr("Review SRT import"))
        self.setAccessibleName(self.tr("Review SRT import"))
        self._candidate: CaptionImportCandidate | None = None
        self._edit_rate = FrameRate(25, 1)
        layout = QVBoxLayout(self)
        self.target = QLabel(self)
        self.target.setObjectName("captionImportTarget")
        self.target.setWordWrap(True)
        layout.addWidget(self.target)
        self.summary = QLabel(self)
        self.summary.setObjectName("captionImportSummary")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.list = QListWidget(self)
        self.list.setObjectName("captionImportCues")
        self.list.setAccessibleName(self.tr("SRT candidate cues"))
        layout.addWidget(self.list)
        form = QFormLayout()
        self.start = QSpinBox(self)
        self.start.setObjectName("captionImportStart")
        self.start.setRange(0, 2_147_483_647)
        self.start.setSuffix(" f")
        self.end = QSpinBox(self)
        self.end.setObjectName("captionImportEnd")
        self.end.setRange(0, 2_147_483_647)
        self.end.setSuffix(" f")
        self.text = QPlainTextEdit(self)
        self.text.setObjectName("captionImportText")
        self.text.setAccessibleName(self.tr("SRT candidate text"))
        self.text.setFixedHeight(72)
        form.addRow(self.tr("Start frame"), self.start)
        form.addRow(self.tr("End frame"), self.end)
        form.addRow(self.tr("Text"), self.text)
        layout.addLayout(form)
        self.diagnostics = QLabel(self)
        self.diagnostics.setObjectName("captionImportDiagnostics")
        self.diagnostics.setWordWrap(True)
        layout.addWidget(self.diagnostics)
        buttons = QDialogButtonBox(self)
        self.correct = QPushButton(self.tr("Apply correction"), self)
        self.correct.setObjectName("captionImportCorrect")
        self.remove = QPushButton(self.tr("Remove cue"), self)
        self.remove.setObjectName("captionImportRemove")
        buttons.addButton(self.correct, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.remove, QDialogButtonBox.ButtonRole.ActionRole)
        self.commit = buttons.addButton(
            self.tr("Commit import"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        self.commit.setObjectName("captionImportCommit")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.correct.clicked.connect(self._on_correct)
        self.remove.clicked.connect(self._on_remove)
        self.commit.clicked.connect(self._on_commit)

    def set_candidate(self, candidate: CaptionImportCandidate) -> None:
        self._candidate = candidate
        self._edit_rate = candidate.request.edit_rate
        target = candidate.request.target
        if target.track_id is not None:
            self.target.setText(
                self.tr("Target track: {track}").format(track=target.track_id)
            )
        else:
            self.target.setText(
                self.tr("Target: new track {name} ({language})").format(
                    name=target.new_track_name or target.new_track_id,
                    language=target.language.tag,
                )
            )
        self._reload()

    def candidate(self) -> CaptionImportCandidate | None:
        return self._candidate

    def _reload(self) -> None:
        candidate = self._candidate
        self.list.blockSignals(True)
        self.list.clear()
        if candidate is not None:
            for cue in candidate.cues:
                item = QListWidgetItem(_cue_row(cue, self._edit_rate))
                item.setData(Qt.ItemDataRole.UserRole, cue.index)
                self.list.addItem(item)
        self.list.blockSignals(False)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.text.clear()
            self.start.setValue(0)
            self.end.setValue(0)
        self._reload_status()

    def _reload_status(self) -> None:
        candidate = self._candidate
        if candidate is None:
            self.summary.setText(self.tr("No SRT candidate"))
            self.diagnostics.clear()
            self.commit.setEnabled(False)
            return
        encoding = candidate.encoding or "unknown"
        self.summary.setText(
            self.tr("{count} cue(s) from {encoding} encoding").format(
                count=len(candidate.cues), encoding=encoding
            )
        )
        reasons = [
            self._diagnostic_text(diagnostic.code)
            for diagnostic in candidate.diagnostics
        ]
        for cue in candidate.cues:
            for diagnostic in cue.diagnostics:
                if diagnostic.code is CaptionImportDiagnosticCode.FRAME_CONVERSION:
                    continue
                reasons.append(
                    self.tr("cue {index}: {reason}").format(
                        index=cue.index,
                        reason=self._diagnostic_text(diagnostic.code),
                    )
                )
        self.diagnostics.setText(
            self.tr("Blocking: {reasons}").format(reasons="; ".join(reasons))
            if reasons
            else self.tr("The candidate is complete and can be committed")
        )
        self.commit.setEnabled(candidate.ready)

    def _diagnostic_text(
        self, code: CaptionImportDiagnosticCode
    ) -> str:
        return self.tr(_DIAGNOSTIC_LABEL[code])

    def _current_index(self) -> int | None:
        item = self.list.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return value if isinstance(value, int) else None

    def _current_cue(self) -> CaptionImportCue | None:
        candidate = self._candidate
        index = self._current_index()
        if candidate is None or index is None:
            return None
        for cue in candidate.cues:
            if cue.index == index:
                return cue
        return None

    def _on_current_changed(self, current, previous) -> None:  # noqa: ANN001
        cue = self._current_cue()
        if cue is None:
            return
        self.text.setPlainText(cue.text)
        if cue.start is not None and cue.duration is not None:
            self.start.setValue(_frame_index(cue.start, self._edit_rate))
            self.end.setValue(
                _frame_index(cue.start + cue.duration, self._edit_rate)
            )

    def _on_correct(self) -> None:
        candidate = self._candidate
        index = self._current_index()
        if candidate is None or index is None:
            return
        start_frame = self.start.value()
        end_frame = self.end.value()
        if end_frame <= start_frame:
            self.diagnostics.setText(
                self.tr("The end frame must be after the start frame")
            )
            return
        start = Time.frames(start_frame, self._edit_rate)
        end = Time.frames(end_frame, self._edit_rate)
        self._candidate = candidate.with_cue(
            index,
            text=self.text.toPlainText(),
            start=start,
            duration=end - start,
        )
        self._reload()

    def _on_remove(self) -> None:
        candidate = self._candidate
        index = self._current_index()
        if candidate is None or index is None:
            return
        self._candidate = candidate.without_cue(index)
        self._reload()

    def _on_commit(self) -> None:
        candidate = self._candidate
        if candidate is None or not candidate.ready:
            return
        self.commit_requested.emit(candidate)
