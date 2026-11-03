"""Private single-form New Project dialog for the Qt product shell."""

from __future__ import annotations

import re
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from movix.core import FrameRate, ProgramCanvas, ProgramSettings

from ._workspace_program_settings import (
    _ProgramSettingsFields,
    _ProgramSettingsParseError,
    _ProgramSettingsScrollArea,
)


#: Common exact edit rates offered by the form. Every entry is an exact
#: rational, so ``23.976`` is ``24000/1001`` and never a rounded float.
COMMON_FRAME_RATES: tuple[tuple[str, FrameRate], ...] = (
    ("23.976", FrameRate(24_000, 1_001)),
    ("24", FrameRate(24, 1)),
    ("25", FrameRate(25, 1)),
    ("29.97", FrameRate(30_000, 1_001)),
    ("30", FrameRate(30, 1)),
    ("50", FrameRate(50, 1)),
    ("59.94", FrameRate(60_000, 1_001)),
    ("60", FrameRate(60, 1)),
)

_DEFAULT_FRAME_RATE = FrameRate(30, 1)
_CUSTOM_ROW = "custom"
_MOVIX_SUFFIX = ".movix"
_ILLEGAL_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class _NewProjectDialog(QDialog):
    """One clear form for name, location, canvas and exact edit rate.

    The form itself is the confirmation: a valid submitted form is the user's
    explicit Create intent, so there is no second "Confirm Canvas" gate. The
    dialog owns dialog-local draft state only; it never creates or mutates a
    Project, a tab or any file.
    """

    LANDSCAPE = (1_920, 1_080, Fraction(1, 1))
    PORTRAIT = (1_080, 1_920, Fraction(1, 1))
    DEFAULT_FRAME_RATE = _DEFAULT_FRAME_RATE

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        initial_path: Path | None = None,
        title: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-new-project-dialog")
        self.setWindowTitle(self.tr("New Project") if title is None else title)
        self.setModal(True)
        self.setMinimumSize(560, 620)
        self.resize(620, 720)
        self._create_enabled = False
        self._rate_custom = False

        self._scroll_area = _ProgramSettingsScrollArea(self)
        self._scroll_area.setObjectName("new-project-dialog-scroll-area")
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        content = QWidget(self._scroll_area)
        content.setObjectName("new-project-dialog-scroll-content")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        heading = QLabel(self.tr("Start with the project essentials"), content)
        heading.setObjectName("new-project-heading")
        layout.addWidget(heading)
        intro = QLabel(
            self.tr(
                "Choose where the project will be saved, then set the canvas "
                "and edit rate. You can refine exact values when needed."
            ),
            content,
        )
        intro.setObjectName("new-project-intro")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        identity = QGroupBox(self.tr("Project"), content)
        identity.setObjectName("new-project-identity")
        details = QFormLayout(identity)
        details.setContentsMargins(14, 14, 14, 14)
        details.setContentsMargins(0, 0, 0, 0)
        details.setHorizontalSpacing(8)
        details.setVerticalSpacing(6)
        details.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        details.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        self.name = QLineEdit(content)
        self.name.setObjectName("new-project-name")
        self.name.setAccessibleName(self.tr("Project name"))
        details.addRow(self.tr("Name"), self.name)
        location_row = QHBoxLayout()
        location_row.setContentsMargins(0, 0, 0, 0)
        location_row.setSpacing(4)
        self.location = QLineEdit(content)
        self.location.setObjectName("new-project-location")
        self.location.setAccessibleName(self.tr("Project location"))
        self.location_browse = QPushButton(self.tr("Browse…"), content)
        self.location_browse.setObjectName("new-project-location-browse")
        self.location_browse.setAutoDefault(False)
        location_row.addWidget(self.location, 1)
        location_row.addWidget(self.location_browse, 0)
        details.addRow(self.tr("Location"), location_row)
        layout.addWidget(identity)

        self.aspect_group = QGroupBox(self.tr("Canvas"), content)
        self.aspect_group.setObjectName("new-project-aspect")
        aspect_layout = QVBoxLayout(self.aspect_group)
        aspect_layout.setContentsMargins(14, 14, 14, 14)
        aspect_layout.setSpacing(6)
        canvas_hint = QLabel(
            self.tr("Canvas is the output frame. It does not change the source media."),
            self.aspect_group,
        )
        canvas_hint.setObjectName("new-project-section-hint")
        canvas_hint.setWordWrap(True)
        aspect_layout.addWidget(canvas_hint)
        self.landscape = QRadioButton(
            self.tr("Landscape (1920 × 1080)"), self.aspect_group
        )
        self.portrait = QRadioButton(
            self.tr("Portrait (1080 × 1920)"), self.aspect_group
        )
        self.custom = QRadioButton(self.tr("Custom frame"), self.aspect_group)
        self.landscape.setObjectName("new-project-landscape")
        self.portrait.setObjectName("new-project-portrait")
        self.custom.setObjectName("new-project-custom")
        for button in (self.landscape, self.portrait, self.custom):
            aspect_layout.addWidget(button)
        layout.addWidget(self.aspect_group)

        timing = QGroupBox(self.tr("Timing"), content)
        timing.setObjectName("new-project-timing")
        timing_layout = QVBoxLayout(timing)
        timing_layout.setContentsMargins(14, 14, 14, 14)
        timing_layout.setSpacing(8)
        timing_hint = QLabel(
            self.tr("Edit rate is the exact frame grid used by the Timeline."),
            timing,
        )
        timing_hint.setObjectName("new-project-section-hint")
        timing_hint.setWordWrap(True)
        timing_layout.addWidget(timing_hint)
        rate_row = QFormLayout()
        rate_row.setContentsMargins(0, 0, 0, 0)
        rate_row.setHorizontalSpacing(8)
        rate_row.setVerticalSpacing(6)
        rate_row.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        rate_row.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        self.frame_rate = QComboBox(content)
        self.frame_rate.setObjectName("new-project-frame-rate")
        self.frame_rate.setAccessibleName(self.tr("Edit rate"))
        for label, rate in COMMON_FRAME_RATES:
            self.frame_rate.addItem(
                f"{label} fps ({rate.numerator}/{rate.denominator})",
                (rate.numerator, rate.denominator),
            )
        self.frame_rate.addItem(self.tr("Custom exact rate…"), None)
        rate_row.addRow(self.tr("Edit rate"), self.frame_rate)
        timing_layout.addLayout(rate_row)
        layout.addWidget(timing)

        self.advanced_toggle = QCheckBox(self.tr("Advanced exact settings"), content)
        self.advanced_toggle.setObjectName("new-project-advanced-toggle")
        layout.addWidget(self.advanced_toggle)

        self.advanced_group = QGroupBox(self.tr("Advanced exact settings"), content)
        self.advanced_group.setObjectName("new-project-advanced-group")
        advanced_layout = QVBoxLayout(self.advanced_group)
        advanced_layout.setContentsMargins(8, 6, 8, 6)
        advanced_layout.setSpacing(4)
        self.fields = _ProgramSettingsFields(self.advanced_group)
        advanced_layout.addWidget(self.fields)
        layout.addWidget(self.advanced_group)

        self.summary = QLabel("", content)
        self.summary.setObjectName("new-project-summary")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

        self.target_preview = QLabel("", content)
        self.target_preview.setObjectName("new-project-target-preview")
        self.target_preview.setWordWrap(True)
        layout.addWidget(self.target_preview)

        self.feedback = QLabel("", content)
        self.feedback.setObjectName("new-project-feedback")
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            parent=content,
        )
        self.create_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.create_button.setText(self.tr("Create"))
        self.create_button.setObjectName("new-project-create")
        self.cancel_button = self.buttons.button(
            QDialogButtonBox.StandardButton.Cancel
        )
        self.cancel_button.setText(self.tr("Cancel"))
        self.cancel_button.setObjectName("new-project-cancel")
        self.cancel_button.setAutoDefault(False)
        layout.addWidget(self.buttons)
        layout.addStretch(1)

        self._scroll_area.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._scroll_area)

        self._scroll_area.watch_focus(
            self.name,
            self.location,
            self.location_browse,
            self.landscape,
            self.portrait,
            self.custom,
            self.frame_rate,
            self.advanced_toggle,
            *self.fields.editors,
            self.create_button,
            self.cancel_button,
        )
        self._set_tab_order()
        self._connect_signals()
        self._project_defaults(initial_path)
        self._refresh()

    # -- public projection -------------------------------------------------
    def program_settings(self) -> ProgramSettings:
        error = self._draft_error()
        if error is not None:
            raise _ProgramSettingsParseError("frame", error)
        return self.fields.parse()

    def project_path(self) -> Path:
        """Return the exact requested target without touching the file system."""

        file_name = self._file_name()
        if not file_name:
            raise ValueError("Project name is required.")
        return Path(self.location.text().strip()) / file_name

    def project_name(self) -> str:
        """Return the requested project name (the target stem).

        The form prevents an empty or illegal name, but this accessor stays
        lexical: the Workspace command still validates the exact target stem.
        """

        return self.name.text()

    # -- dialog ------------------------------------------------------------
    def accept(self) -> None:
        if self._draft_error() is not None:
            self._refresh()
            return
        super().accept()

    # -- construction helpers ---------------------------------------------
    def _connect_signals(self) -> None:
        self.name.textChanged.connect(self._refresh)
        self.location.textChanged.connect(self._refresh)
        self.location_browse.clicked.connect(self._choose_location)
        self.landscape.clicked.connect(
            lambda: self._select_frame(self.LANDSCAPE)
        )
        self.portrait.clicked.connect(lambda: self._select_frame(self.PORTRAIT))
        self.custom.clicked.connect(self._select_custom_frame)
        self.frame_rate.activated.connect(self._frame_rate_activated)
        self.advanced_toggle.toggled.connect(self._advanced_toggled)
        for editor in self.fields.editors:
            editor.textEdited.connect(
                lambda _text, field=editor: self._precision_edited(field)
            )
            editor.textChanged.connect(self._refresh)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def _set_tab_order(self) -> None:
        order = (
            self.name,
            self.location,
            self.location_browse,
            self.landscape,
            self.portrait,
            self.custom,
            self.frame_rate,
            self.advanced_toggle,
            *self.fields.editors,
            self.create_button,
            self.cancel_button,
        )
        for previous, current in zip(order, order[1:]):
            QWidget.setTabOrder(previous, current)

    def _project_defaults(self, initial_path: Path | None) -> None:
        if initial_path is not None:
            self.location.setText(str(initial_path.parent))
            self.name.setText(initial_path.stem)
        else:
            self.location.setText(self._default_location())
        self.landscape.setChecked(True)
        self.fields.set_canvas(*self.LANDSCAPE)
        self._write_frame_rate(_DEFAULT_FRAME_RATE)
        self._set_canvas_read_only(True)
        self._set_rate_read_only(True)
        self.advanced_group.setVisible(False)

    def _default_location(self) -> str:
        location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.MoviesLocation
        )
        if not location:
            location = QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.HomeLocation
            )
        if not location:
            return str(Path.home())
        return location

    def _choose_location(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            self.tr("Choose Project Folder"),
            self.location.text().strip() or self._default_location(),
        )
        if selected:
            self.location.setText(selected)

    # -- draft mutation ----------------------------------------------------
    def _select_frame(self, frame: tuple[int, int, Fraction]) -> None:
        self.fields.set_canvas(*frame)
        self._set_canvas_read_only(True)
        self._refresh()

    def _select_custom_frame(self) -> None:
        self._set_canvas_read_only(False)
        self.advanced_group.setVisible(True)
        self.advanced_toggle.setChecked(True)
        self._refresh()
        self.fields.width.setFocus(Qt.FocusReason.OtherFocusReason)

    def _frame_rate_activated(self, index: int) -> None:
        value = self.frame_rate.itemData(index)
        if value is None:
            self._rate_custom = True
            self._set_rate_read_only(False)
            self.advanced_group.setVisible(True)
            self.advanced_toggle.setChecked(True)
            self._refresh()
            self.fields.rate_numerator.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        self._rate_custom = False
        numerator, denominator = value
        self._write_frame_rate(FrameRate(numerator, denominator))
        self._set_rate_read_only(True)
        self._refresh()

    def _precision_edited(self, editor: QLineEdit) -> None:
        if editor in self.fields.canvas_editors:
            if not self.custom.isChecked():
                self.custom.setChecked(True)
            self.advanced_group.setVisible(True)
            self.advanced_toggle.setChecked(True)
        else:
            # A hand-edited exact rate is the custom-rate choice and must not be
            # collapsed back onto a matching common row.
            self._rate_custom = True
        self._refresh()

    def _advanced_toggled(self, checked: bool) -> None:
        self.advanced_group.setVisible(checked or self.custom.isChecked())
        self._refresh()

    def _write_frame_rate(self, rate: FrameRate) -> None:
        self.fields.rate_numerator.setText(str(rate.numerator))
        self.fields.rate_denominator.setText(str(rate.denominator))

    def _sync_frame_rate_selector(self) -> None:
        custom_row = self.frame_rate.count() - 1
        index = custom_row
        if not self._rate_custom:
            numerator = _positive_int(self.fields.rate_numerator.text())
            denominator = _positive_int(self.fields.rate_denominator.text())
            rate = (
                None
                if numerator is None or denominator is None
                else FrameRate(numerator, denominator)
            )
            if rate is not None:
                for row, (_label, candidate) in enumerate(COMMON_FRAME_RATES):
                    if candidate == rate:
                        index = row
                        break
        self.frame_rate.setCurrentIndex(index)
        self._set_rate_read_only(index != custom_row)

    def _set_canvas_read_only(self, read_only: bool) -> None:
        for editor in self.fields.canvas_editors:
            editor.setReadOnly(read_only)

    def _set_rate_read_only(self, read_only: bool) -> None:
        for editor in (self.fields.rate_numerator, self.fields.rate_denominator):
            editor.setReadOnly(read_only)

    # -- validation --------------------------------------------------------
    def _project_stem(self) -> str:
        """Return the requested target stem, dropping one ``.movix`` suffix.

        Validation and the exact target path share this one normalization, so a
        name can never pass validation and then fail while building the path.
        """

        name = self.name.text()
        if name.lower().endswith(_MOVIX_SUFFIX):
            return name[: -len(_MOVIX_SUFFIX)]
        return name

    def _file_name(self) -> str:
        stem = self._project_stem()
        return f"{stem}{_MOVIX_SUFFIX}" if stem else ""

    def _name_error(self) -> str | None:
        raw = self.name.text()
        if not raw or not raw.strip():
            return self.tr("Enter a project name.")
        stem = self._project_stem()
        if not stem:
            return self.tr(
                "The project name must be more than the .movix extension."
            )
        if stem != stem.strip():
            return self.tr("The project name cannot start or end with a space.")
        if stem.endswith("."):
            return self.tr("The project name cannot end with a period.")
        if _ILLEGAL_NAME.search(stem):
            return self.tr("The project name cannot contain \\ / : * ? \" < > |.")
        return None

    def _location_error(self) -> str | None:
        raw = self.location.text().strip()
        if not raw:
            return self.tr("Choose a folder for the project.")
        try:
            if not Path(raw).is_dir():
                return self.tr("The chosen folder does not exist.")
        except OSError:
            return self.tr("The chosen folder cannot be inspected.")
        return None

    def _draft_error(self) -> str | None:
        for error in (self._name_error(), self._location_error()):
            if error is not None:
                return error
        try:
            self.fields.parse()
        except _ProgramSettingsParseError as error:
            return str(error)
        except (TypeError, ValueError) as error:
            return str(error)
        return None

    def _refresh(self) -> None:
        self._sync_frame_rate_selector()
        settings = None
        error = self._draft_error()
        if error is None:
            try:
                settings = self.fields.parse()
            except (TypeError, ValueError):
                settings = None
        self._create_enabled = error is None and settings is not None
        self.create_button.setEnabled(self._create_enabled)
        self.feedback.setText("" if error is None else error)
        self.summary.setText("" if settings is None else _summary_text(settings))
        if self._name_error() is None and self._location_error() is None:
            self.target_preview.setText(
                self.tr("Project file: {path}").format(path=self.project_path())
            )
        else:
            self.target_preview.clear()
        self.create_button.setToolTip(
            self.tr("Create the project with these settings.")
            if self._create_enabled
            else (error or "")
        )


def _positive_int(raw: str) -> int | None:
    try:
        value = int(raw, 10)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _summary_text(settings: ProgramSettings) -> str:
    canvas = settings.canvas
    rate = settings.edit_rate
    return (
        f"{canvas.width_pixels} × {canvas.height_pixels}"
        f" · PAR {canvas.pixel_aspect_ratio.numerator}/"
        f"{canvas.pixel_aspect_ratio.denominator}"
        f" · {rate.numerator}/{rate.denominator} fps"
    )


__all__: list[str] = []
