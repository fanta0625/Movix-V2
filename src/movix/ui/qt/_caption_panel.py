"""Caption Track, cue and style editor for the Workspace Inspector.

Owner: movix.ui.qt. This panel is a view and an intent source only: every
commit is one command payload handed to the Workspace Command Router, which is
the single writer of the Core Project and the single history transaction
boundary. Nothing here mutates the Project, holds a second history or keeps a
second caption truth.

The panel deliberately speaks in exact program frames and per-mille style
fractions so the Inspector can never introduce a float second or a pixel
position into the Project.
"""

from __future__ import annotations

from fractions import Fraction

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from movix.app import (
    AddCaptionCueCommandPayload,
    AddCaptionTrackCommandPayload,
    CaptionCheckCode,
    CaptionCheckResult,
    MergeCaptionCuesCommandPayload,
    RemoveCaptionCuesCommandPayload,
    RemoveCaptionTrackCommandPayload,
    ReplaceCaptionFontCommandPayload,
    SetCaptionCueCommandPayload,
    SetCaptionLanguageCommandPayload,
    SetCaptionStyleCommandPayload,
    SetMainCaptionTrackCommandPayload,
    SplitCaptionCueCommandPayload,
    CaptionImportTarget,
    check_caption_track,
    plan_caption_split_text,
)
from movix.core import (
    CAPTION_BACKGROUND_PADDING_FRACTION_MAX,
    CAPTION_MAX_WIDTH_FRACTION_MAX,
    CAPTION_OUTLINE_WIDTH_FRACTION_MAX,
    CAPTION_SHADOW_OFFSET_FRACTION_MAX,
    CAPTION_SIZE_FRACTION_MAX,
    CAPTION_SIZE_FRACTION_MIN,
    CAPTION_WEIGHTS,
    CaptionAlignment,
    CaptionBackground,
    CaptionColor,
    CaptionCue,
    CaptionFont,
    CaptionLanguage,
    CaptionOutline,
    CaptionPosition,
    CaptionShadow,
    CaptionStyle,
    CaptionTrack,
    CoreError,
    FrameRate,
    Project,
    Time,
    TrackKind,
)
from movix.export import (
    evaluate_caption_burn_in,
    evaluate_caption_sidecar,
)

__all__: list[str] = []

_PER_MILLE = 1000
_CHECK_TEXT: dict[CaptionCheckCode, str] = {
    CaptionCheckCode.EMPTY_TEXT: "empty text",
    CaptionCheckCode.NON_POSITIVE_RANGE: "non-positive duration",
    CaptionCheckCode.FRAME_MISALIGNED: "not frame aligned",
    CaptionCheckCode.OUT_OF_PROGRAM_RANGE: "beyond the Program end",
    CaptionCheckCode.OVERLAP: "overlapping cues",
    CaptionCheckCode.VERY_SHORT: "very short cue",
    CaptionCheckCode.INVALID_TEXT: "invalid text",
}


def _per_mille(value: Fraction) -> int:
    return int(value * _PER_MILLE + Fraction(1, 2))


def _fraction(per_mille: int) -> Fraction:
    return Fraction(int(per_mille), _PER_MILLE)


def _frame_index(at: Time, edit_rate: FrameRate) -> int:
    position = at.to_fraction() * Fraction(
        edit_rate.numerator, edit_rate.denominator
    )
    return position.numerator // position.denominator


def _cue_label(cue: CaptionCue, edit_rate: FrameRate) -> str:
    start = _frame_index(cue.start, edit_rate)
    end = _frame_index(cue.end, edit_rate)
    text = " ".join(cue.text.splitlines())
    if len(text) > 48:
        text = text[:47] + "\u2026"
    return f"{start:>6} \u2192 {end:>6}  {text}"


class _CaptionColorEditor(QGroupBox):
    """Four 8-bit channel editors for one caption color."""

    def __init__(self, title: str, prefix: str, parent: QWidget) -> None:
        super().__init__(title, parent)
        layout = QFormLayout(self)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        layout.setContentsMargins(0, 0, 0, 0)
        self._channels: dict[str, QSpinBox] = {}
        for name in ("Red", "Green", "Blue", "Alpha"):
            editor = QSpinBox(self)
            editor.setObjectName(prefix + name)
            editor.setRange(0, 255)
            editor.setAccessibleName(self.tr(name))
            layout.addRow(self.tr(name), editor)
            self._channels[name.lower()] = editor

    def value(self) -> CaptionColor:
        return CaptionColor(
            self._channels["red"].value(),
            self._channels["green"].value(),
            self._channels["blue"].value(),
            self._channels["alpha"].value(),
        )

    def set_value(self, color: CaptionColor) -> None:
        for name, editor in self._channels.items():
            editor.blockSignals(True)
            editor.setValue(int(getattr(color, name)))
            editor.blockSignals(False)

    def editors(self) -> tuple[QSpinBox, ...]:
        return tuple(self._channels.values())


class _CaptionCuePanel(QGroupBox):
    """The ordered cue list plus one exact frame/time cue editor."""

    cue_selected = Signal(str)
    add_requested = Signal(object)
    set_requested = Signal(object)
    remove_requested = Signal(object)
    split_requested = Signal(object)
    merge_requested = Signal(object)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setTitle(self.tr("Cues"))
        self.setObjectName("captionCuePanel")
        self._edit_rate = FrameRate(25, 1)
        self._cues: dict[str, CaptionCue] = {}
        self._order: list[str] = []
        self._suppress_selection = False
        # The exact persisted cue currently loaded into the editor. A plain
        # re-projection of an unchanged cue keeps the user's draft; any real cue
        # change (this Apply, Undo, another surface) reloads and drops it.
        self._loaded_cue: CaptionCue | None = None
        self._loading_cue = False
        self._draft_dirty = False
        layout = QVBoxLayout(self)
        self.list = QListWidget(self)
        self.list.setObjectName("captionCueList")
        self.list.setAccessibleName(self.tr("Caption cue list"))
        self.list.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection
        )
        layout.addWidget(self.list)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.start = QSpinBox(self)
        self.start.setObjectName("captionCueStart")
        self.start.setRange(0, 2_147_483_647)
        self.start.setSuffix(" f")
        self.end = QSpinBox(self)
        self.end.setObjectName("captionCueEnd")
        self.end.setRange(0, 2_147_483_647)
        self.end.setSuffix(" f")
        self.text = QPlainTextEdit(self)
        self.text.setObjectName("captionCueText")
        self.text.setAccessibleName(self.tr("Caption text"))
        self.text.setTabChangesFocus(True)
        self.text.setFixedHeight(72)
        form.addRow(self.tr("Start frame"), self.start)
        form.addRow(self.tr("End frame"), self.end)
        form.addRow(self.tr("Text"), self.text)
        layout.addLayout(form)
        buttons = QGridLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(4)
        self.add = QPushButton(self.tr("Add cue"), self)
        self.add.setObjectName("captionCueAdd")
        self.apply = QPushButton(self.tr("Apply cue"), self)
        self.apply.setObjectName("captionCueApply")
        self.apply.setProperty("movixAction", "primary")
        self.delete = QPushButton(self.tr("Delete cue"), self)
        self.delete.setObjectName("captionCueDelete")
        self.duplicate = QPushButton(self.tr("Duplicate cue"), self)
        self.duplicate.setObjectName("captionCueDuplicate")
        self.split = QPushButton(self.tr("Split cue"), self)
        self.split.setObjectName("captionCueSplit")
        self.merge = QPushButton(self.tr("Merge cues"), self)
        self.merge.setObjectName("captionCueMerge")
        for index, button in enumerate(
            (
                self.add,
                self.apply,
                self.delete,
                self.duplicate,
                self.split,
                self.merge,
            )
        ):
            buttons.addWidget(button, index, 0)
        layout.addLayout(buttons)
        self.feedback = QLabel(self)
        self.feedback.setObjectName("captionCueFeedback")
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        self.pending = QLabel("", self)
        self.pending.setObjectName("captionCuePending")
        self.pending.setWordWrap(True)
        layout.addWidget(self.pending)
        self.checks = QLabel(self)
        self.checks.setObjectName("captionChecks")
        self.checks.setWordWrap(True)
        layout.addWidget(self.checks)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.add.clicked.connect(self._on_add)
        self.apply.clicked.connect(self._on_apply)
        self.delete.clicked.connect(self._on_delete)
        self.duplicate.clicked.connect(self._on_duplicate)
        self.split.clicked.connect(self._on_split)
        self.merge.clicked.connect(self._on_merge)
        self.text.textChanged.connect(self._mark_draft_dirty)
        self.start.valueChanged.connect(self._mark_draft_dirty)
        self.end.valueChanged.connect(self._mark_draft_dirty)
        self.apply.setToolTip(self.tr(
            "Apply writes the cue text and its start/end frames. Enter in the "
            "caption text starts a new line."
        ))
        self._update_draft_state()

    def _mark_draft_dirty(self, *_args: object) -> None:
        if self._loading_cue:
            return
        self._draft_dirty = True
        self._update_draft_state()

    def _update_draft_state(self) -> None:
        pending = self._draft_dirty and self.current_id() is not None
        self.pending.setText(self.tr("Unapplied edits") if pending else "")
        self.pending.setVisible(pending)

    def set_track(
        self,
        caption: CaptionTrack | None,
        *,
        edit_rate: FrameRate,
        locked: bool,
        checks: CaptionCheckResult | None,
        keep_selection: str | None,
    ) -> None:
        """Show one track's cues; never rewrites the Project."""

        self._edit_rate = edit_rate
        self._cues = {} if caption is None else {c.id: c for c in caption.cues}
        self._order = [] if caption is None else [c.id for c in caption.cues]
        self.list.blockSignals(True)
        self.list.clear()
        for cue_id in self._order:
            item = QListWidgetItem(_cue_label(self._cues[cue_id], edit_rate))
            item.setData(Qt.ItemDataRole.UserRole, cue_id)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, cue_id)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._select(keep_selection)
        enabled = caption is not None and not locked
        for widget in (self.add, self.apply, self.delete, self.duplicate,
                       self.split, self.merge):
            widget.setEnabled(enabled)
        self.text.setReadOnly(not enabled)
        self.checks.setText(self._checks_text(checks))
        if locked:
            self.feedback.setText(
                self.tr("Track is locked. Unlock it to edit captions.")
            )
        elif caption is None:
            self.feedback.setText(self.tr("No Caption Track selected"))
        else:
            self.feedback.clear()

    def _checks_text(self, checks: CaptionCheckResult | None) -> str:
        if checks is None:
            return ""
        if not checks.findings:
            return self.tr("Checks: {count} cues, no findings").format(
                count=checks.checked_cue_count
            )
        parts = [
            f"{_CHECK_TEXT[finding.code]} ({', '.join(finding.cue_ids)})"
            for finding in checks.findings
        ]
        return self.tr("Checks: {findings}").format(findings="; ".join(parts))

    def _select(self, cue_id: str | None) -> None:
        # Restoring a projection must never emit a user selection: the list is
        # rebuilt on every Project refresh, and a selection there would drag the
        # Program playhead around. Only a real user change emits.
        self._suppress_selection = True
        try:
            for index in range(self.list.count()):
                item = self.list.item(index)
                if item.data(Qt.ItemDataRole.UserRole) == cue_id:
                    self.list.setCurrentItem(item)
                    break
            else:
                if self.list.count():
                    self.list.setCurrentRow(0)
                else:
                    self._loading_cue = True
                    try:
                        self.text.clear()
                        self.start.setValue(0)
                        self.end.setValue(0)
                    finally:
                        self._loading_cue = False
                    self._loaded_cue = None
                    self._draft_dirty = False
                    self._update_draft_state()
        finally:
            self._suppress_selection = False

    def selected_ids(self) -> tuple[str, ...]:
        identifiers = []
        for item in self.list.selectedItems():
            cue_id = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(cue_id, str):
                identifiers.append(cue_id)
        return tuple(identifiers)

    def current_id(self) -> str | None:
        item = self.list.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return value if isinstance(value, str) else None

    def _on_current_changed(self, current, previous) -> None:  # noqa: ANN001
        cue_id = self.current_id()
        cue = None if cue_id is None else self._cues.get(cue_id)
        if cue is None:
            return
        if self._loaded_cue != cue:
            self._load_cue_fields(cue)
        if not self._suppress_selection:
            self.cue_selected.emit(cue_id)

    def _load_cue_fields(self, cue: CaptionCue) -> None:
        """Adopt one persisted cue and drop any stale draft."""

        self._loading_cue = True
        try:
            self.start.blockSignals(True)
            self.end.blockSignals(True)
            self.start.setValue(_frame_index(cue.start, self._edit_rate))
            self.end.setValue(_frame_index(cue.end, self._edit_rate))
            self.start.blockSignals(False)
            self.end.blockSignals(False)
            self.text.setPlainText(cue.text)
        finally:
            self._loading_cue = False
        self._loaded_cue = cue
        self._draft_dirty = False
        self._update_draft_state()

    def _draft_range(self) -> tuple[Time, Time] | None:
        start_frame = self.start.value()
        end_frame = self.end.value()
        if end_frame <= start_frame:
            self.feedback.setText(
                self.tr("The cue end frame must be after its start frame")
            )
            return None
        return (
            Time.frames(start_frame, self._edit_rate),
            Time.frames(end_frame, self._edit_rate),
        )

    def _on_add(self) -> None:
        text = self.text.toPlainText()
        if not text.strip():
            self.feedback.setText(self.tr("Caption text cannot be empty"))
            return
        resolved = self._draft_range()
        if resolved is None:
            return
        start, end = resolved
        self.add_requested.emit(
            (text, start, end - start)
        )

    def _on_apply(self) -> None:
        cue_id = self.current_id()
        if cue_id is None:
            return
        text = self.text.toPlainText()
        if not text.strip():
            self.feedback.setText(self.tr("Caption text cannot be empty"))
            return
        resolved = self._draft_range()
        if resolved is None:
            return
        start, end = resolved
        self.set_requested.emit((cue_id, text, start, end - start))
        self.apply.setText(self.tr("Apply cue"))

    def _on_delete(self) -> None:
        identifiers = self.selected_ids()
        if identifiers:
            self.remove_requested.emit(identifiers)

    def _on_duplicate(self) -> None:
        cue_id = self.current_id()
        cue = None if cue_id is None else self._cues.get(cue_id)
        if cue is None:
            return
        last_end = max(
            (value.end for value in self._cues.values()),
            default=cue.end,
        )
        start = max(cue.end, last_end)
        self.add_requested.emit((cue.text, start, cue.duration))

    def _on_split(self) -> None:
        cue_id = self.current_id()
        cue = None if cue_id is None else self._cues.get(cue_id)
        if cue is None:
            return
        start_frame = self.start.value()
        end_frame = self.end.value()
        if end_frame - start_frame < 2:
            self.feedback.setText(
                self.tr("A cue needs at least two frames to be split")
            )
            return
        at_frame = start_frame + (end_frame - start_frame) // 2
        at = Time.frames(at_frame, self._edit_rate)
        planned = plan_caption_split_text(
            cue.text,
            cue_range=cue.timeline_range,
            at=at,
        )
        if planned is None:
            self.feedback.setText(
                self.tr(
                    "This cue text cannot be split at the current frame. "
                    "Edit the text or move the split frame."
                )
            )
            return
        left_text, right_text = planned
        self.feedback.setText(
            self.tr("Split preview: left \u201c{left}\u201d / right \u201c{right}\u201d")
            .format(left=left_text, right=right_text)
        )
        self.split_requested.emit((cue_id, at, left_text, right_text))

    def _on_merge(self) -> None:
        identifiers = self.selected_ids()
        if len(identifiers) != 2:
            self.feedback.setText(
                self.tr("Select exactly two cues on this track to merge")
            )
            return
        first, second = sorted(
            identifiers, key=lambda value: self._order.index(value)
        )
        left = self._cues[first]
        right = self._cues[second]
        joined = f"{left.text}\n{right.text}"
        self.merge_requested.emit((first, second, joined))


class _CaptionStylePanel(QGroupBox):
    """The single controlled style of one Caption Track."""

    style_requested = Signal(object)
    font_replace_requested = Signal(object)
    font_check_requested = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setTitle(self.tr("Track style"))
        self.setObjectName("captionStylePanel")
        self._track_id: str | None = None
        self._identity: tuple[str, CaptionStyle, bool] | None = None
        self._locked = False
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.family = QComboBox(self)
        self.family.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.family.setMinimumContentsLength(12)
        # A font name is only usable when it is readable: keep the readable
        # minimum so a narrow Inspector wraps the row instead of clipping it.
        self.family.setMinimumWidth(self.family.minimumSizeHint().width())
        self.family.setObjectName("captionFontFamily")
        self.family.setEditable(False)
        self.weight = QComboBox(self)
        self.weight.setObjectName("captionFontWeight")
        for value in CAPTION_WEIGHTS:
            self.weight.addItem(str(value), value)
        self.italic = QCheckBox(self.tr("Italic"), self)
        self.italic.setObjectName("captionFontItalic")
        self.size = self._permille(
            "captionSize", _per_mille(CAPTION_SIZE_FRACTION_MIN),
            _per_mille(CAPTION_SIZE_FRACTION_MAX),
        )
        self.alignment = QComboBox(self)
        self.alignment.setObjectName("captionAlignment")
        for token in CaptionAlignment:
            self.alignment.addItem(token.value, token)
        self.position_x = self._permille("captionPositionX", 0, _PER_MILLE)
        self.position_y = self._permille("captionPositionY", 0, _PER_MILLE)
        self.max_width = self._permille(
            "captionMaxWidth",
            _per_mille(Fraction(1, 10)),
            _per_mille(CAPTION_MAX_WIDTH_FRACTION_MAX),
        )
        form.addRow(self.tr("Font family"), self.family)
        form.addRow(self.tr("Font weight"), self.weight)
        form.addRow(QLabel(self), self.italic)
        form.addRow(self.tr("Size (\u2030 of canvas height)"), self.size)
        form.addRow(self.tr("Alignment"), self.alignment)
        form.addRow(self.tr("Anchor X (\u2030 of width)"), self.position_x)
        form.addRow(self.tr("Anchor Y (\u2030 of height)"), self.position_y)
        form.addRow(self.tr("Wrap width (\u2030 of width)"), self.max_width)
        layout.addLayout(form)
        self.color = _CaptionColorEditor(self.tr("Text color"), "captionColor",
                                         self)
        self.outline_enabled = QCheckBox(self.tr("Outline"), self)
        self.outline_enabled.setObjectName("captionOutlineEnabled")
        self.outline_width = self._permille(
            "captionOutlineWidth", 0,
            _per_mille(CAPTION_OUTLINE_WIDTH_FRACTION_MAX),
        )
        self.outline_color = _CaptionColorEditor(
            self.tr("Outline color"), "captionOutlineColor", self
        )
        self.shadow_enabled = QCheckBox(self.tr("Shadow"), self)
        self.shadow_enabled.setObjectName("captionShadowEnabled")
        self.shadow_x = self._permille(
            "captionShadowOffsetX",
            -_per_mille(CAPTION_SHADOW_OFFSET_FRACTION_MAX),
            _per_mille(CAPTION_SHADOW_OFFSET_FRACTION_MAX),
        )
        self.shadow_y = self._permille(
            "captionShadowOffsetY",
            -_per_mille(CAPTION_SHADOW_OFFSET_FRACTION_MAX),
            _per_mille(CAPTION_SHADOW_OFFSET_FRACTION_MAX),
        )
        self.shadow_color = _CaptionColorEditor(
            self.tr("Shadow color"), "captionShadowColor", self
        )
        self.background_enabled = QCheckBox(self.tr("Solid background"), self)
        self.background_enabled.setObjectName("captionBackgroundEnabled")
        self.background_padding = self._permille(
            "captionBackgroundPadding", 0,
            _per_mille(CAPTION_BACKGROUND_PADDING_FRACTION_MAX),
        )
        self.background_color = _CaptionColorEditor(
            self.tr("Background color"), "captionBackgroundColor", self
        )
        for widget in (self.color,):
            layout.addWidget(widget)
        outline_row = QVBoxLayout()
        outline_row.addWidget(
            self.outline_enabled, 0, Qt.AlignmentFlag.AlignLeft
        )
        outline_row.addWidget(QLabel(self.tr("Width (\u2030)"), self))
        outline_row.addWidget(self.outline_width)
        layout.addLayout(outline_row)
        layout.addWidget(self.outline_color)
        shadow_row = QVBoxLayout()
        shadow_row.addWidget(
            self.shadow_enabled, 0, Qt.AlignmentFlag.AlignLeft
        )
        shadow_row.addWidget(QLabel(self.tr("Offset X (\u2030)"), self))
        shadow_row.addWidget(self.shadow_x)
        shadow_row.addWidget(QLabel(self.tr("Offset Y (\u2030)"), self))
        shadow_row.addWidget(self.shadow_y)
        layout.addLayout(shadow_row)
        layout.addWidget(self.shadow_color)
        background_row = QVBoxLayout()
        background_row.addWidget(
            self.background_enabled, 0, Qt.AlignmentFlag.AlignLeft
        )
        background_row.addWidget(QLabel(self.tr("Padding (\u2030)"), self))
        background_row.addWidget(self.background_padding)
        layout.addLayout(background_row)
        layout.addWidget(self.background_color)
        self.apply = QPushButton(self.tr("Apply track style"), self)
        self.apply.setProperty("movixAction", "primary")
        self.apply.setObjectName("captionStyleApply")
        layout.addWidget(self.apply)
        self.feedback = QLabel(self)
        self.feedback.setObjectName("captionStyleFeedback")
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        self.font_status = QLabel(self)
        self.font_status.setObjectName("captionFontStatus")
        self.font_status.setWordWrap(True)
        layout.addWidget(self.font_status)
        replace_row = QVBoxLayout()
        self.replacement_family = QComboBox(self)
        self.replacement_family.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.replacement_family.setMinimumContentsLength(12)
        self.replacement_family.setObjectName("captionReplacementFamily")
        self.replacement_summary = QLabel(self)
        self.replacement_summary.setObjectName("captionReplacementSummary")
        self.replacement_summary.setWordWrap(True)
        replace_row.addWidget(self.replacement_family)
        layout.addWidget(self.replacement_summary)
        self.replace_font = QPushButton(self.tr("Replace font"), self)
        self.replace_font.setObjectName("captionFontReplace")
        self.check_font = QPushButton(self.tr("Re-check font"), self)
        self.check_font.setObjectName("captionFontCheck")
        replace_row.addWidget(self.replace_font)
        replace_row.addWidget(self.check_font)
        layout.addLayout(replace_row)
        self.apply.clicked.connect(self._on_apply)
        self.replace_font.clicked.connect(self._on_replace)
        self.check_font.clicked.connect(self.font_check_requested.emit)

    def _permille(self, name: str, minimum: int, maximum: int) -> QSpinBox:
        editor = QSpinBox(self)
        editor.setObjectName(name)
        editor.setRange(minimum, maximum)
        return editor

    def set_available_families(self, families: tuple[str, ...]) -> None:
        for combo in (self.family, self.replacement_family):
            previous = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for family in families:
                combo.addItem(family, family)
            index = combo.findData(previous)
            combo.setCurrentIndex(max(0, index))
            combo.blockSignals(False)

    def set_track(
        self,
        track_id: str | None,
        caption: CaptionTrack | None,
        *,
        locked: bool,
        font_status: str,
    ) -> None:
        self._track_id = track_id
        self._locked = locked
        enabled = track_id is not None and not locked
        self.apply.setEnabled(enabled)
        self.replace_font.setEnabled(enabled)
        for widget in self._style_widgets():
            widget.setEnabled(enabled)
        self.font_status.setText(font_status)
        if caption is None:
            self._identity = None
            self.feedback.setText(self.tr("No Caption Track selected"))
            return
        identity = (track_id or "", caption.style, locked)
        if identity == self._identity:
            return
        self._identity = identity
        self._load_style(caption.style)
        if locked:
            self.feedback.setText(
                self.tr("Track is locked. Unlock it to change the style.")
            )
        else:
            self.feedback.clear()

    def _style_widgets(self) -> tuple[QWidget, ...]:
        widgets: list[QWidget] = [
            self.family, self.weight, self.italic, self.size, self.alignment,
            self.position_x, self.position_y, self.max_width,
            self.outline_enabled, self.outline_width,
            self.shadow_enabled, self.shadow_x, self.shadow_y,
            self.background_enabled, self.background_padding,
        ]
        for editor in (
            self.color,
            self.outline_color,
            self.shadow_color,
            self.background_color,
        ):
            widgets.append(editor)
            widgets.extend(editor.editors())
        return tuple(widgets)

    def _load_style(self, style: CaptionStyle) -> None:
        blocked = self._style_widgets()
        for widget in blocked:
            widget.blockSignals(True)
        index = self.family.findData(style.font.family)
        if index >= 0:
            self.family.setCurrentIndex(index)
        weight_index = self.weight.findData(style.font.weight)
        if weight_index >= 0:
            self.weight.setCurrentIndex(weight_index)
        self.italic.setChecked(style.font.italic)
        self.size.setValue(_per_mille(style.size_fraction))
        alignment_index = self.alignment.findData(style.alignment)
        if alignment_index >= 0:
            self.alignment.setCurrentIndex(alignment_index)
        self.position_x.setValue(_per_mille(style.position.x_fraction))
        self.position_y.setValue(_per_mille(style.position.y_fraction))
        self.max_width.setValue(_per_mille(style.max_width_fraction))
        self.color.set_value(style.color)
        self.outline_enabled.setChecked(style.outline.enabled)
        self.outline_width.setValue(_per_mille(style.outline.width_fraction))
        self.outline_color.set_value(style.outline.color)
        self.shadow_enabled.setChecked(style.shadow.enabled)
        self.shadow_x.setValue(_per_mille(style.shadow.offset_x_fraction))
        self.shadow_y.setValue(_per_mille(style.shadow.offset_y_fraction))
        self.shadow_color.set_value(style.shadow.color)
        self.background_enabled.setChecked(style.background.enabled)
        self.background_padding.setValue(
            _per_mille(style.background.padding_fraction)
        )
        self.background_color.set_value(style.background.color)
        for widget in blocked:
            widget.blockSignals(False)

    def draft_style(self) -> CaptionStyle | str:
        """Build the exact style from the current widgets or a stable reason."""

        family = self.family.currentData()
        if not isinstance(family, str) or not family:
            return "caption_style_font_missing"
        outline_width = _fraction(self.outline_width.value())
        if self.outline_enabled.isChecked() and outline_width == 0:
            return "caption_outline_width_zero"
        try:
            return CaptionStyle(
                font=CaptionFont(
                    family,
                    int(self.weight.currentData() or 400),
                    self.italic.isChecked(),
                ),
                size_fraction=_fraction(self.size.value()),
                color=self.color.value(),
                alignment=CaptionAlignment(self.alignment.currentData()),
                outline=CaptionOutline(
                    self.outline_enabled.isChecked(),
                    outline_width,
                    self.outline_color.value(),
                ),
                shadow=CaptionShadow(
                    self.shadow_enabled.isChecked(),
                    _fraction(self.shadow_x.value()),
                    _fraction(self.shadow_y.value()),
                    self.shadow_color.value(),
                ),
                background=CaptionBackground(
                    self.background_enabled.isChecked(),
                    self.background_color.value(),
                    _fraction(self.background_padding.value()),
                ),
                position=CaptionPosition(
                    _fraction(self.position_x.value()),
                    _fraction(self.position_y.value()),
                ),
                max_width_fraction=_fraction(self.max_width.value()),
            )
        except CoreError as error:
            reason = error.details.get("reason")
            return reason if isinstance(reason, str) else "invalid_caption_style"

    def _on_apply(self) -> None:
        if self._track_id is None or self._locked:
            return
        style = self.draft_style()
        if isinstance(style, str):
            self.feedback.setText(self.tr("The caption style is not valid"))
            return
        self.style_requested.emit((self._track_id, style))

    def _on_replace(self) -> None:
        if self._track_id is None or self._locked:
            return
        family = self.replacement_family.currentData()
        if not isinstance(family, str) or not family:
            self.feedback.setText(self.tr("Choose a replacement font family"))
            return
        self.font_replace_requested.emit((self._track_id, family))

    def set_replacement_summary(self, text: str) -> None:
        self.replacement_summary.setText(text)


class _CaptionPanel(QGroupBox):
    """One per-tab Caption editor: tracks, cues, style, import and delivery."""

    track_requested = Signal(object)
    cue_requested = Signal(object)
    rename_requested = Signal(str, str)
    import_requested = Signal()
    sidecar_requested = Signal()
    cue_selected = Signal(str)
    font_observed = Signal(object)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("captionPanel")
        self._project: Project | None = None
        self._version: object = None
        self._selection: tuple[str, ...] = ()
        self._selected_cue_id: str | None = None
        self._families: tuple[str, ...] = ()
        self._font_status: dict[str, str] = {}
        layout = QVBoxLayout(self)
        track_form = QFormLayout()
        track_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.track = QComboBox(self)
        self.track.setObjectName("captionTrackSelect")
        self.language = QLineEdit(self)
        self.language.setObjectName("captionLanguage")
        self.language.setAccessibleName(self.tr("Caption language tag"))
        self.name = QLineEdit(self)
        self.name.setObjectName("captionTrackName")
        self.name.setAccessibleName(self.tr("Caption track name"))
        track_form.addRow(self.tr("Caption track"), self.track)
        track_form.addRow(self.tr("Language (BCP-47)"), self.language)
        track_form.addRow(self.tr("Track name"), self.name)
        layout.addLayout(track_form)
        track_buttons = QGridLayout()
        track_buttons.setContentsMargins(0, 0, 0, 0)
        track_buttons.setSpacing(4)
        self.add_track = QPushButton(self.tr("Add caption track"), self)
        self.add_track.setObjectName("captionTrackAdd")
        self.rename_track = QPushButton(self.tr("Rename track"), self)
        self.rename_track.setObjectName("captionTrackRename")
        self.delete_track = QPushButton(self.tr("Delete track"), self)
        self.delete_track.setObjectName("captionTrackDelete")
        self.apply_language = QPushButton(self.tr("Apply language"), self)
        self.apply_language.setObjectName("captionLanguageApply")
        for index, button in enumerate(
            (self.add_track, self.rename_track, self.delete_track,
             self.apply_language)
        ):
            track_buttons.addWidget(button, index, 0)
        layout.addLayout(track_buttons)
        main_row = QVBoxLayout()
        self.set_main = QPushButton(self.tr("Set as main captions"), self)
        self.set_main.setObjectName("captionMainSet")
        self.clear_main = QPushButton(self.tr("Clear main captions"), self)
        self.clear_main.setObjectName("captionMainClear")
        self.main_status = QLabel(self)
        self.main_status.setObjectName("captionMainStatus")
        self.main_status.setWordWrap(True)
        main_row.addWidget(self.set_main)
        main_row.addWidget(self.clear_main)
        layout.addLayout(main_row)
        layout.addWidget(self.main_status)
        self.feedback = QLabel(self)
        self.feedback.setObjectName("captionFeedback")
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        self.cues = _CaptionCuePanel(self)
        layout.addWidget(self.cues)
        self.style = _CaptionStylePanel(self)
        layout.addWidget(self.style)
        delivery_form = QFormLayout()
        delivery_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.burn_in_status = QLabel(self)
        self.burn_in_status.setObjectName("captionBurnInStatus")
        self.burn_in_status.setWordWrap(True)
        self.sidecar_status = QLabel(self)
        self.sidecar_status.setObjectName("captionSidecarStatus")
        self.sidecar_status.setWordWrap(True)
        delivery_form.addRow(self.tr("Burn-in"), self.burn_in_status)
        delivery_form.addRow(self.tr("SRT sidecar"), self.sidecar_status)
        layout.addLayout(delivery_form)
        delivery_buttons = QVBoxLayout()
        self.import_srt = QPushButton(self.tr("Import SRT\u2026"), self)
        self.import_srt.setObjectName("captionImportSrt")
        self.export_sidecar = QPushButton(self.tr("Export SRT sidecar\u2026"),
                                          self)
        self.export_sidecar.setObjectName("captionExportSidecar")
        delivery_buttons.addWidget(self.import_srt)
        delivery_buttons.addWidget(self.export_sidecar)
        layout.addLayout(delivery_buttons)
        self.track.currentIndexChanged.connect(self._on_track_changed)
        self.add_track.clicked.connect(self._on_add_track)
        self.rename_track.clicked.connect(self._on_rename_track)
        self.delete_track.clicked.connect(self._on_delete_track)
        self.apply_language.clicked.connect(self._on_apply_language)
        self.set_main.clicked.connect(self._on_set_main)
        self.clear_main.clicked.connect(self._on_clear_main)
        self.import_srt.clicked.connect(self.import_requested.emit)
        self.export_sidecar.clicked.connect(self.sidecar_requested.emit)
        self.cues.cue_selected.connect(self._on_cue_selected)
        self.cues.add_requested.connect(self._on_add_cue)
        self.cues.set_requested.connect(self._on_set_cue)
        self.cues.remove_requested.connect(self._on_remove_cues)
        self.cues.split_requested.connect(self._on_split_cue)
        self.cues.merge_requested.connect(self._on_merge_cues)
        self.style.style_requested.connect(
            lambda payload: self.track_requested.emit(
                SetCaptionStyleCommandPayload(*payload)
            )
        )
        self.style.font_replace_requested.connect(self._on_replace_font)
        self.style.font_check_requested.connect(self._on_check_font)

    # -- projection -----------------------------------------------------

    def set_font_families(self, families: tuple[str, ...]) -> None:
        self._families = families
        self.style.set_available_families(families)
        self.add_track.setEnabled(bool(families))

    def project(
        self,
        project: Project,
        version: object,
        *,
        selected_cue_id: str | None = None,
        keep_drafts: bool = False,
    ) -> None:
        """Project one tab's Project; drafts survive an unchanged revision."""

        unchanged = self._project is project and self._version == version
        self._project = project
        previous_track = self.current_track_id()
        self.language.setText("")
        self.name.setText("")
        self.track.blockSignals(True)
        self.track.clear()
        for track in project.timeline.tracks:
            if track.kind is not TrackKind.CAPTION:
                continue
            main = " \u2605" if (
                project.sequence.main_caption_track_id == track.id
            ) else ""
            self.track.addItem(f"{track.name}{main}", track.id)
        index = self.track.findData(previous_track)
        self.track.setCurrentIndex(max(0, index))
        self.track.blockSignals(False)
        self._version = version
        self._selected_cue_id = selected_cue_id
        main_id = project.sequence.main_caption_track_id
        if main_id is None:
            self.main_status.setText(self.tr("No main Caption Track"))
        else:
            track = project.timeline.get_track(main_id)
            self.main_status.setText(
                self.tr("Main captions: {name} ({language})").format(
                    name=track.name, language=track.caption.language.tag
                )
            )
        self.clear_main.setEnabled(main_id is not None)
        self._refresh(keep_drafts=unchanged and keep_drafts)
        self.import_srt.setEnabled(True)
        self.add_track.setEnabled(bool(self._families))

    def current_track_id(self) -> str | None:
        value = self.track.currentData()
        return value if isinstance(value, str) else None

    def select_track(self, track_id: str) -> bool:
        """Show one Caption Track's cues without producing a user intent.

        The Timeline can select a cue that belongs to another Caption Track; the
        Inspector then has to project that track so its list shows the same
        selected cue. Switching here is a projection change only: it emits no
        request and never rewrites the Project.
        """

        if not isinstance(track_id, str) or not track_id:
            return False
        index = self.track.findData(track_id)
        if index < 0:
            return False
        if index != self.track.currentIndex():
            self.track.blockSignals(True)
            try:
                self.track.setCurrentIndex(index)
            finally:
                self.track.blockSignals(False)
            self._selected_cue_id = None
            self._refresh(keep_drafts=False)
        return True

    def _current_caption(self) -> CaptionTrack | None:
        track_id = self.current_track_id()
        if self._project is None or track_id is None:
            return None
        return self._project.timeline.get_track(track_id).caption

    def _refresh(self, *, keep_drafts: bool) -> None:
        project = self._project
        track_id = self.current_track_id()
        if project is None or track_id is None:
            self.cues.set_track(
                None,
                edit_rate=self._edit_rate(),
                locked=False,
                checks=None,
                keep_selection=None,
            )
            self.style.set_track(None, None, locked=False, font_status="")
            self.burn_in_status.setText(self.tr("No main Caption Track"))
            self.sidecar_status.setText(self.tr("No main Caption Track"))
            self.rename_track.setEnabled(False)
            self.delete_track.setEnabled(False)
            self.apply_language.setEnabled(False)
            self.set_main.setEnabled(False)
            self.export_sidecar.setEnabled(False)
            return
        track = project.timeline.get_track(track_id)
        caption = track.caption
        if caption is None:
            return
        edit_rate = self._edit_rate()
        if not keep_drafts:
            self.language.setText(caption.language.tag)
            self.name.setText(track.name)
        checks = check_caption_track(
            caption,
            edit_rate=edit_rate,
            program_duration=project.timeline.duration,
        )
        self.cues.set_track(
            caption,
            edit_rate=edit_rate,
            locked=track.locked,
            checks=checks,
            keep_selection=self._selected_cue_id,
        )
        self.style.set_track(
            track_id,
            caption,
            locked=track.locked,
            font_status=self._font_status.get(
                track_id, self.tr("Font reliability has not been observed yet")
            ),
        )
        self._refresh_delivery(project, track_id)
        self.rename_track.setEnabled(not track.locked)
        self.delete_track.setEnabled(not track.locked)
        self.apply_language.setEnabled(not track.locked)
        self.set_main.setEnabled(
            not track.locked and project.sequence.main_caption_track_id != track_id
        )

    def _refresh_delivery(self, project: Project, track_id: str) -> None:
        burn_in = evaluate_caption_burn_in(project)
        sidecar = evaluate_caption_sidecar(project)
        main_id = project.sequence.main_caption_track_id
        if main_id != track_id:
            self.burn_in_status.setText(
                self.tr("This track is not the main caption track")
            )
        elif burn_in.ready:
            self.burn_in_status.setText(
                self.tr("Burn-in ready: {count} cues, font available").format(
                    count=burn_in.cue_count
                )
            )
        else:
            self.burn_in_status.setText(
                self.tr("Burn-in blocked: {reason}").format(
                    reason=self._block_text(burn_in.reason)
                )
            )
        if sidecar.ready:
            self.sidecar_status.setText(
                self.tr("SRT sidecar ready: {count} cues, text and time only")
                .format(count=sidecar.cue_count)
            )
        else:
            self.sidecar_status.setText(
                self.tr("SRT sidecar blocked: {reason}").format(
                    reason=self._sidecar_block_text(sidecar.reason)
                )
            )
        self.export_sidecar.setEnabled(sidecar.ready)

    def _block_text(self, reason: object) -> str:
        return {
            "caption_burn_in_no_main_track": self.tr("no main track"),
            "caption_burn_in_empty_track": self.tr("the track has no cues"),
            "caption_burn_in_font_missing": self.tr(
                "the selected font is not available"
            ),
            "caption_burn_in_glyph_missing": self.tr(
                "the selected font is missing glyphs"
            ),
            "caption_burn_in_font_observer_unavailable": self.tr(
                "font discovery is unavailable"
            ),
        }.get(getattr(reason, "value", ""), self.tr("not ready"))

    def _sidecar_block_text(self, reason: object) -> str:
        return {
            "caption_sidecar_no_main_track": self.tr("no main track"),
            "caption_sidecar_empty_track": self.tr("the track has no cues"),
        }.get(getattr(reason, "value", ""), self.tr("not ready"))

    def _edit_rate(self) -> FrameRate:
        if self._project is None:
            return FrameRate(25, 1)
        return self._project.sequence.program_settings.edit_rate

    def set_font_status(self, track_id: str, text: str) -> None:
        self._font_status[track_id] = text
        if track_id == self.current_track_id():
            self.style.font_status.setText(text)
            self.style.set_replacement_summary(text)

    def set_feedback(self, text: str) -> None:
        self.feedback.setText(text)

    def set_cue_feedback(self, text: str) -> None:
        self.cues.feedback.setText(text)

    # -- intents --------------------------------------------------------

    def _on_track_changed(self) -> None:
        self._selected_cue_id = None
        self._refresh(keep_drafts=False)

    def _on_cue_selected(self, cue_id: str) -> None:
        self._selected_cue_id = cue_id
        self.cue_selected.emit(cue_id)

    def _on_add_track(self) -> None:
        if not self._families:
            self.feedback.setText(self.tr("Font discovery is unavailable"))
            return
        language = self.language.text().strip() or "und"
        name = self.name.text().strip() or language
        try:
            resolved_language = CaptionLanguage(language)
        except CoreError:
            self.feedback.setText(
                self.tr("The language tag is not a valid BCP-47 tag")
            )
            return
        self.track_requested.emit(
            AddCaptionTrackCommandPayload(
                name,
                resolved_language,
                CaptionStyle.default(font_family=self._families[0]),
            )
        )

    def _on_rename_track(self) -> None:
        track_id = self.current_track_id()
        name = self.name.text().strip()
        if track_id is None or not name:
            self.feedback.setText(self.tr("Track name cannot be empty"))
            return
        self.rename_requested.emit(track_id, name)

    def _on_delete_track(self) -> None:
        track_id = self.current_track_id()
        if track_id is None or self._project is None:
            return
        main_id = self._project.sequence.main_caption_track_id
        self.track_requested.emit(
            RemoveCaptionTrackCommandPayload(
                track_id,
                main_caption_track_id=None,
                clears_main_caption_track=main_id == track_id,
            )
        )

    def _on_apply_language(self) -> None:
        track_id = self.current_track_id()
        if track_id is None:
            return
        try:
            language = CaptionLanguage(self.language.text().strip())
        except CoreError:
            self.feedback.setText(
                self.tr("The language tag is not a valid BCP-47 tag")
            )
            return
        self.track_requested.emit(
            SetCaptionLanguageCommandPayload(track_id, language)
        )

    def _on_set_main(self) -> None:
        track_id = self.current_track_id()
        if track_id is None:
            return
        self.track_requested.emit(SetMainCaptionTrackCommandPayload(track_id))

    def _on_clear_main(self) -> None:
        self.track_requested.emit(SetMainCaptionTrackCommandPayload(None))

    def _on_add_cue(self, payload: object) -> None:
        track_id = self.current_track_id()
        if track_id is None or not isinstance(payload, tuple):
            return
        text, start, duration = payload
        self.cue_requested.emit(
            AddCaptionCueCommandPayload(track_id, text, start, duration)
        )

    def _on_set_cue(self, payload: object) -> None:
        track_id = self.current_track_id()
        if track_id is None or not isinstance(payload, tuple):
            return
        cue_id, text, start, duration = payload
        self.cue_requested.emit(
            SetCaptionCueCommandPayload(track_id, cue_id, text, start, duration)
        )

    def _on_remove_cues(self, cue_ids: object) -> None:
        track_id = self.current_track_id()
        if track_id is None or not isinstance(cue_ids, tuple):
            return
        self.cue_requested.emit(RemoveCaptionCuesCommandPayload(track_id,
                                                               cue_ids))

    def _on_split_cue(self, payload: object) -> None:
        track_id = self.current_track_id()
        if track_id is None or not isinstance(payload, tuple):
            return
        cue_id, at, left_text, right_text = payload
        self.cue_requested.emit(
            SplitCaptionCueCommandPayload(
                track_id, cue_id, at, left_text, right_text
            )
        )

    def _on_merge_cues(self, payload: object) -> None:
        track_id = self.current_track_id()
        if track_id is None or not isinstance(payload, tuple):
            return
        first_cue_id, second_cue_id, text = payload
        self.cue_requested.emit(
            MergeCaptionCuesCommandPayload(
                track_id, first_cue_id, second_cue_id, text
            )
        )

    def _on_replace_font(self, payload: object) -> None:
        track_id = self.current_track_id()
        caption = self._current_caption()
        if track_id is None or caption is None or not isinstance(payload, tuple):
            return
        _, family = payload
        original = caption.style.font
        if family == original.family:
            self.style.set_replacement_summary(
                self.tr("The replacement font is the current font")
            )
            return
        self.style.set_replacement_summary(
            self.tr(
                "Replace the font of {count} cue(s) on this track: {original} "
                "\u2192 {target}. This is one undoable Project change."
            ).format(
                count=len(caption.cues),
                original=original.family,
                target=family,
            )
        )
        self.track_requested.emit(
            ReplaceCaptionFontCommandPayload(
                (track_id,),
                CaptionFont(family, original.weight, original.italic),
            )
        )

    def _on_check_font(self) -> None:
        track_id = self.current_track_id()
        caption = self._current_caption()
        if track_id is None or caption is None:
            return
        self.font_observed.emit((track_id, caption.style.font))

    def import_target(
        self, *, new_track_id: str, name: str
    ) -> CaptionImportTarget | str:
        """Return the import target, or a stable reason why none is known.

        Importing into a new Caption Track needs an explicit language: the
        Caption language identity is never guessed from the file name, the
        system locale or the track order.
        """

        caption = self._current_caption()
        track_id = self.current_track_id()
        if caption is not None and track_id is not None:
            return CaptionImportTarget(track_id=track_id)
        raw_language = self.language.text().strip()
        if not raw_language:
            return "caption_import_language_required"
        try:
            language = CaptionLanguage(raw_language)
        except CoreError:
            return "caption_import_language_invalid"
        if not self._families:
            return "caption_import_font_unavailable"
        return CaptionImportTarget(
            new_track_id=new_track_id,
            new_track_name=self.name.text().strip() or name,
            language=language,
            style=CaptionStyle.default(font_family=self._families[0]),
            set_as_main=True,
        )
