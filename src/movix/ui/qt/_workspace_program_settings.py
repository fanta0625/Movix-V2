from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re
from typing import Callable

try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import (
        QDialog,
        QDialogButtonBox,
        QFormLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QRadioButton,
        QScrollArea,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import CommandState
from movix.core import FrameRate, ProgramCanvas, ProgramSettings

from ._workspace_inspector import _WorkspaceInspector


@dataclass(frozen=True, slots=True)
class _ProgramSettingsParseError(ValueError):
    field_name: str
    message: str

    def __str__(self) -> str:
        return self.message


class _ProgramSettingsFields(QWidget):
    _FIELD_MINIMUM_WIDTH = 96

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-program-settings-fields")
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(3)
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        form.setFormAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        self.width = _field("program-settings-width", form, "Width (px)")
        self.height = _field("program-settings-height", form, "Height (px)")
        self.par_numerator = _field(
            "program-settings-par-numerator", form, "PAR numerator"
        )
        self.par_denominator = _field(
            "program-settings-par-denominator", form, "PAR denominator"
        )
        self.rate_numerator = _field(
            "program-settings-rate-numerator", form, "Rate numerator"
        )
        self.rate_denominator = _field(
            "program-settings-rate-denominator", form, "Rate denominator"
        )
        self._set_tab_order()

    def _set_tab_order(self) -> None:
        for previous, current in zip(self.editors, self.editors[1:]):
            QWidget.setTabOrder(previous, current)

    @property
    def editors(self) -> tuple[QLineEdit, ...]:
        return (
            self.width,
            self.height,
            self.par_numerator,
            self.par_denominator,
            self.rate_numerator,
            self.rate_denominator,
        )

    @property
    def canvas_editors(self) -> tuple[QLineEdit, ...]:
        return (
            self.width,
            self.height,
            self.par_numerator,
            self.par_denominator,
        )

    def raw_signature(self) -> tuple[str, ...]:
        return tuple(editor.text() for editor in self.editors)

    def set_settings(self, settings: ProgramSettings) -> None:
        canvas = settings.canvas
        values = (
            canvas.width_pixels,
            canvas.height_pixels,
            canvas.pixel_aspect_ratio.numerator,
            canvas.pixel_aspect_ratio.denominator,
            settings.edit_rate.numerator,
            settings.edit_rate.denominator,
        )
        for editor, value in zip(self.editors, values, strict=True):
            editor.setText(str(value))

    def set_canvas(self, width: int, height: int, par: Fraction) -> None:
        values = (width, height, par.numerator, par.denominator)
        for editor, value in zip(self.canvas_editors, values, strict=True):
            editor.setText(str(value))

    def parse(self) -> ProgramSettings:
        width = _positive_decimal(self.width.text(), "width")
        height = _positive_decimal(self.height.text(), "height")
        par_numerator = _positive_decimal(
            self.par_numerator.text(), "pixel aspect numerator"
        )
        par_denominator = _positive_decimal(
            self.par_denominator.text(), "pixel aspect denominator"
        )
        rate_numerator = _positive_decimal(
            self.rate_numerator.text(), "edit-rate numerator"
        )
        rate_denominator = _positive_decimal(
            self.rate_denominator.text(), "edit-rate denominator"
        )
        return ProgramSettings(
            FrameRate(rate_numerator, rate_denominator),
            ProgramCanvas(
                width,
                height,
                Fraction(par_numerator, par_denominator),
            ),
        )


class _ProgramSettingsScrollArea(QScrollArea):
    """Keep focused controls visible without owning settings state."""

    def watch_focus(self, *widgets: QWidget) -> None:
        for widget in widgets:
            widget.installEventFilter(self)

    def eventFilter(self, watched: QWidget, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FocusIn:
            self.ensureWidgetVisible(watched)
        return super().eventFilter(watched, event)


class _ProgramSettingsPanel(QGroupBox):
    """Per-tab raw draft; it never owns or mutates a Project."""

    def __init__(
        self,
        settings: ProgramSettings,
        project_revision: int,
        *,
        apply_callback: Callable[["_ProgramSettingsPanel"], None],
        reset_callback: Callable[["_ProgramSettingsPanel"], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-program-settings-panel")
        self._apply_callback = apply_callback
        self._reset_callback = reset_callback
        self._base_project_revision = project_revision
        layout = QVBoxLayout(self)
        self._scroll_area = _ProgramSettingsScrollArea(self)
        self._scroll_area.setObjectName("program-settings-scroll-area")
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._scroll_content = QWidget(self._scroll_area)
        self._scroll_content.setObjectName("program-settings-scroll-content")
        content_layout = QVBoxLayout(self._scroll_content)
        content_layout.setContentsMargins(6, 6, 6, 6)
        content_layout.setSpacing(6)
        self.fields = _ProgramSettingsFields(self._scroll_content)
        content_layout.addWidget(self.fields)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(4)
        self.apply_button = QPushButton("Apply", self._scroll_content)
        self.apply_button.setObjectName("program-settings-apply")
        self.reset_button = QPushButton("Reset", self._scroll_content)
        self.reset_button.setObjectName("program-settings-reset")
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.reset_button)
        buttons.addStretch(1)
        content_layout.addLayout(buttons)
        self.feedback = QLabel(self._scroll_content)
        self.feedback.setObjectName("program-settings-feedback")
        self.feedback.setWordWrap(True)
        content_layout.addWidget(self.feedback)
        content_layout.addStretch(1)
        self._scroll_area.setWidget(self._scroll_content)
        layout.addWidget(self._scroll_area)
        self._scroll_area.watch_focus(
            *self.fields.editors,
            self.apply_button,
            self.reset_button,
        )
        QWidget.setTabOrder(self.fields.rate_denominator, self.apply_button)
        QWidget.setTabOrder(self.apply_button, self.reset_button)
        self.apply_button.clicked.connect(lambda: self._apply_callback(self))
        self.reset_button.clicked.connect(lambda: self._reset_callback(self))
        for editor in self.fields.editors:
            editor.textEdited.connect(self._draft_changed)
        self.project(settings, project_revision)

    def install_inspector(
        self, editors: dict[str, tuple[QWidget, ...]],
    ) -> None:
        """Keep Program drafts intact while separating the property pages."""
        self.layout().removeWidget(self._scroll_area)
        self.inspector = _WorkspaceInspector(
            self._scroll_area, editors, self,
        )
        self.layout().addWidget(self.inspector)

    @property
    def base_project_revision(self) -> int:
        return self._base_project_revision

    def parse(self) -> ProgramSettings:
        return self.fields.parse()

    def project(self, settings: ProgramSettings, project_revision: int) -> None:
        self.fields.set_settings(settings)
        self._base_project_revision = project_revision
        self.feedback.clear()

    def update_command_state(self, state: CommandState) -> None:
        self.apply_button.setEnabled(state.enabled)
        reason = "" if state.reason_code is None else state.reason_code.value
        self.apply_button.setToolTip(reason)

    def show_validation_error(self, error: BaseException) -> None:
        self.feedback.setText(str(error))
        if isinstance(error, _ProgramSettingsParseError):
            editors = {
                "width": self.fields.width,
                "height": self.fields.height,
                "pixel aspect numerator": self.fields.par_numerator,
                "pixel aspect denominator": self.fields.par_denominator,
                "edit-rate numerator": self.fields.rate_numerator,
                "edit-rate denominator": self.fields.rate_denominator,
            }
            editor = editors.get(error.field_name)
            if editor is not None:
                editor.setFocus(Qt.FocusReason.OtherFocusReason)
                editor.selectAll()
                self._scroll_area.ensureWidgetVisible(editor)
                return
        self._scroll_area.ensureWidgetVisible(self.feedback)

    def show_feedback(self, message: str) -> None:
        self.feedback.setText(message)
        self._scroll_area.ensureWidgetVisible(self.feedback)

    def _draft_changed(self, _text: str) -> None:
        self.feedback.clear()


class _ProgramSettingsDialog(QDialog):
    """Exact ProgramSettings confirmation used by New project creation."""

    LANDSCAPE = (1_920, 1_080, Fraction(1, 1))
    PORTRAIT = (1_080, 1_920, Fraction(1, 1))

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        fixed_edit_rate: FrameRate | None = None,
        title: str = "Program Settings",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self._confirmed_signature: tuple[str, ...] | None = None
        layout = QVBoxLayout(self)
        self._scroll_area = _ProgramSettingsScrollArea(self)
        self._scroll_area.setObjectName("program-settings-dialog-scroll-area")
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        content = QWidget(self._scroll_area)
        content.setObjectName("program-settings-dialog-scroll-content")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        preset_layout = QVBoxLayout()
        self.landscape = QRadioButton("Landscape (1920 × 1080)", content)
        self.portrait = QRadioButton("Portrait (1080 × 1920)", content)
        self.custom = QRadioButton("Custom", content)
        self.landscape.setObjectName("program-settings-landscape")
        self.portrait.setObjectName("program-settings-portrait")
        self.custom.setObjectName("program-settings-custom")
        for button in (self.landscape, self.portrait, self.custom):
            preset_layout.addWidget(button)
        content_layout.addLayout(preset_layout)
        self.fields = _ProgramSettingsFields(content)
        content_layout.addWidget(self.fields)
        self.suggestion = QLabel(content)
        self.suggestion.setObjectName("program-settings-rate-suggestion")
        self.suggestion.setWordWrap(True)
        content_layout.addWidget(self.suggestion)
        self.confirm_button = QPushButton(
            "Confirm Canvas",
            content,
        )
        self.confirm_button.setObjectName("program-settings-confirm")
        content_layout.addWidget(self.confirm_button)
        self.feedback = QLabel(content)
        self.feedback.setObjectName("program-settings-dialog-feedback")
        self.feedback.setWordWrap(True)
        content_layout.addWidget(self.feedback)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            parent=content,
        )
        self.create_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.create_button.setText("Create" if fixed_edit_rate is not None else "Continue")
        self.create_button.setEnabled(False)
        content_layout.addWidget(self.buttons)
        content_layout.addStretch(1)
        self._scroll_area.setWidget(content)
        layout.addWidget(self._scroll_area)
        cancel_button = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._scroll_area.watch_focus(
            self.landscape,
            self.portrait,
            self.custom,
            *self.fields.editors,
            self.confirm_button,
            self.create_button,
            cancel_button,
        )
        QWidget.setTabOrder(self.landscape, self.portrait)
        QWidget.setTabOrder(self.portrait, self.custom)
        QWidget.setTabOrder(self.custom, self.fields.width)
        QWidget.setTabOrder(self.fields.rate_denominator, self.confirm_button)
        QWidget.setTabOrder(self.confirm_button, self.create_button)
        QWidget.setTabOrder(self.create_button, cancel_button)

        self.landscape.clicked.connect(
            lambda: self._select_preset(self.LANDSCAPE)
        )
        self.portrait.clicked.connect(lambda: self._select_preset(self.PORTRAIT))
        self.custom.clicked.connect(self._select_custom)
        self.confirm_button.clicked.connect(self.confirm)
        self.buttons.accepted.connect(self._accept_if_confirmed)
        self.buttons.rejected.connect(self.reject)
        for editor in self.fields.editors:
            editor.textChanged.connect(self._invalidate_confirmation)

        self.landscape.setChecked(True)
        self.fields.set_canvas(*self.LANDSCAPE)
        if fixed_edit_rate is not None:
            self.fields.rate_numerator.setText(str(fixed_edit_rate.numerator))
            self.fields.rate_denominator.setText(str(fixed_edit_rate.denominator))
            self.fields.rate_numerator.setReadOnly(True)
            self.fields.rate_denominator.setReadOnly(True)
            self.suggestion.setText(
                f"Edit rate is fixed at {fixed_edit_rate.numerator}/{fixed_edit_rate.denominator}."
            )
        else:
            self.fields.rate_numerator.clear()
            self.fields.rate_denominator.clear()
            self.suggestion.setText(
                "No source Timeline edit rate exists. Enter and confirm an exact edit rate."
            )
        self._set_canvas_read_only(True)
        self._invalidate_confirmation()

    @property
    def canvas_confirmed(self) -> bool:
        return self._confirmed_signature == self.fields.raw_signature()

    def program_settings(self) -> ProgramSettings:
        if not self.canvas_confirmed:
            raise _ProgramSettingsParseError(
                "width", "Program settings must be explicitly confirmed"
            )
        return self.fields.parse()

    def confirm(self) -> None:
        try:
            self.fields.parse()
        except (ValueError, TypeError) as error:
            self._invalidate_confirmation()
            self.feedback.setText(str(error))
            self._scroll_area.ensureWidgetVisible(self.feedback)
            return
        self._confirmed_signature = self.fields.raw_signature()
        self.feedback.clear()
        self.create_button.setEnabled(True)

    def _select_preset(self, preset: tuple[int, int, Fraction]) -> None:
        self._set_canvas_read_only(True)
        self.fields.set_canvas(*preset)
        self._invalidate_confirmation()

    def _select_custom(self) -> None:
        self._set_canvas_read_only(False)
        self._invalidate_confirmation()
        self.fields.width.setFocus(Qt.FocusReason.OtherFocusReason)

    def _set_canvas_read_only(self, read_only: bool) -> None:
        for editor in self.fields.canvas_editors:
            editor.setReadOnly(read_only)

    def _invalidate_confirmation(self, _text: str | None = None) -> None:
        self._confirmed_signature = None
        self.create_button.setEnabled(False)

    def _accept_if_confirmed(self) -> None:
        if not self.canvas_confirmed:
            return
        try:
            self.fields.parse()
        except (ValueError, TypeError) as error:
            self._invalidate_confirmation()
            self.feedback.setText(str(error))
            self._scroll_area.ensureWidgetVisible(self.feedback)
            return
        self.accept()


def _field(object_name: str, form: QFormLayout, label: str) -> QLineEdit:
    editor = QLineEdit()
    editor.setObjectName(object_name)
    editor.setMinimumWidth(_ProgramSettingsFields._FIELD_MINIMUM_WIDTH)
    editor.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
    form.addRow(label, editor)
    return editor


_DECIMAL_INTEGER = re.compile(r"[0-9]+", re.ASCII)


def _positive_decimal(raw: str, field_name: str) -> int:
    if not isinstance(raw, str) or _DECIMAL_INTEGER.fullmatch(raw) is None:
        raise _ProgramSettingsParseError(
            field_name,
            f"{field_name} must be a positive decimal integer",
        )
    try:
        value = int(raw, 10)
    except ValueError as error:
        raise _ProgramSettingsParseError(
            field_name,
            f"{field_name} is outside the supported integer input range",
        ) from error
    if value <= 0:
        raise _ProgramSettingsParseError(
            field_name,
            f"{field_name} must be greater than zero",
        )
    return value


__all__: list[str] = []
