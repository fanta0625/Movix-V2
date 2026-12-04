from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re
from typing import Callable

try:
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtWidgets import (
        QFormLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPushButton,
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


def _translate(source: str) -> str:
    """Translate one Program settings surface string."""

    return QCoreApplication.translate("_ProgramSettingsPanel", source)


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
        self.width = _field("program-settings-width", form, _translate("Width (px)"))
        self.height = _field(
            "program-settings-height", form, _translate("Height (px)")
        )
        # A ratio is one value, so it is one row: the denominator sits beside
        # its numerator instead of on a separate line that has to be read
        # together with it.
        self.par_numerator = _inline_editor("program-settings-par-numerator")
        self.par_denominator = _inline_editor(
            "program-settings-par-denominator"
        )
        form.addRow(
            _translate("Pixel aspect"),
            _ratio_row(self.par_numerator, self.par_denominator, self),
        )
        self.rate_numerator = _inline_editor("program-settings-rate-numerator")
        self.rate_denominator = _inline_editor(
            "program-settings-rate-denominator"
        )
        form.addRow(
            _translate("Edit rate"),
            _ratio_row(self.rate_numerator, self.rate_denominator, self),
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
        width = _positive_decimal(self.width.text(), "width", _translate("Width"))
        height = _positive_decimal(
            self.height.text(), "height", _translate("Height")
        )
        par_numerator = _positive_decimal(
            self.par_numerator.text(),
            "pixel aspect numerator",
            _translate("Pixel aspect numerator"),
        )
        par_denominator = _positive_decimal(
            self.par_denominator.text(),
            "pixel aspect denominator",
            _translate("Pixel aspect denominator"),
        )
        rate_numerator = _positive_decimal(
            self.rate_numerator.text(),
            "edit-rate numerator",
            _translate("Edit-rate numerator"),
        )
        rate_denominator = _positive_decimal(
            self.rate_denominator.text(),
            "edit-rate denominator",
            _translate("Edit-rate denominator"),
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
        self.apply_button = QPushButton(
            _translate("Apply"), self._scroll_content
        )
        self.apply_button.setObjectName("program-settings-apply")
        self.apply_button.setProperty("movixAction", "primary")
        self.reset_button = QPushButton(
            _translate("Reset"), self._scroll_content
        )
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

    def update_command_state(
        self,
        state: CommandState,
        reason_text: str = "",
    ) -> None:
        """Project the command gate; ``reason_text`` stays user-readable.

        The owner passes the already translated reason so this panel never
        shows a typed command-gate token.
        """

        self.apply_button.setEnabled(state.enabled)
        self.apply_button.setToolTip(reason_text)
        self.apply_button.setStatusTip(reason_text)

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


def _inline_editor(object_name: str) -> QLineEdit:
    """One exact-value editor that is placed by its caller."""

    editor = QLineEdit()
    editor.setObjectName(object_name)
    editor.setMinimumWidth(_ProgramSettingsFields._FIELD_MINIMUM_WIDTH)
    editor.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
    return editor


def _ratio_row(
    numerator: QLineEdit, denominator: QLineEdit, parent: QWidget
) -> QWidget:
    """Place one exact ratio on a single line."""

    row = QWidget(parent)
    row.setObjectName("movix-ratio-row")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(numerator, 1)
    slash = QLabel("/", row)
    slash.setObjectName("movix-ratio-slash")
    slash.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(slash)
    layout.addWidget(denominator, 1)
    return row


def _field(object_name: str, form: QFormLayout, label: str) -> QLineEdit:
    editor = QLineEdit()
    editor.setObjectName(object_name)
    editor.setMinimumWidth(_ProgramSettingsFields._FIELD_MINIMUM_WIDTH)
    editor.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
    form.addRow(label, editor)
    return editor


_DECIMAL_INTEGER = re.compile(r"[0-9]+", re.ASCII)


def _positive_decimal(raw: str, field_name: str, label: str) -> int:
    if not isinstance(raw, str) or _DECIMAL_INTEGER.fullmatch(raw) is None:
        raise _ProgramSettingsParseError(
            field_name,
            _translate("%1: enter a whole number greater than zero.").replace(
                "%1", label
            ),
        )
    try:
        value = int(raw, 10)
    except ValueError as error:
        raise _ProgramSettingsParseError(
            field_name,
            _translate("%1: this number is too large to use here.").replace(
                "%1", label
            ),
        ) from error
    if value <= 0:
        raise _ProgramSettingsParseError(
            field_name,
            _translate("%1: enter a whole number greater than zero.").replace(
                "%1", label
            ),
        )
    return value


__all__: list[str] = []
