"""Program Monitor creative LUT inspector.

Owner: movix.ui.qt. This module is presentation plus user intent only. The
persistent Clip reference comes from the Project projection, the browsable
library is the single ``movix.media`` LUT library, and every pixel is produced
by the shared native compositor. Nothing here writes Project state directly,
generates a thumbnail render, or becomes a second LUT truth.

Browsing is monitor-only: selecting a library entry publishes a session-only
``MonitorVideoParameterDraft`` carrying the candidate reference, so the user
sees the real Program frame before applying anything. Applying, retuning the
intensity, resetting it and removing the LUT are each exactly one explicit
intent, which the Workspace Command Router turns into one history transaction.
"""

from __future__ import annotations

from fractions import Fraction

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from movix.app.clip_lut import build_lut_library_items
from movix.app.monitor_draft import MonitorVideoParameterDraft
from movix.core import ClipCreativeLut
from movix.media import LutLibrary, LutResourceError, default_lut_library
from movix.ui import ClipLutProjection, LutLibraryItem
from movix.ui._numeric_text import _fraction_text, _parse_fraction

from ._inspector_slider import _InspectorSliderField

__all__ = ["ClipLutPanel"]

_INTENSITY_STEPS = 100


def _percent_label(value: Fraction) -> str:
    """Render one exact intensity as the label's whole percent (display only)."""

    return str(round(float(value) * 100))


class ClipLutPanel(QWidget):
    """Browse, preview, apply, retune and remove one Clip's creative LUT.

    The panel emits intent only. Illegal intensity input never reaches a
    command: the exact Fraction is validated first, a failure reverts the field
    to the accepted value and shows localized feedback. A locked Track disables
    every persistent control and states the reason, while browsing stays
    available because it never writes the Project.
    """

    lut_applied = Signal(object)
    lut_removed = Signal(object)
    candidate_previewed = Signal(object)
    # True while the intensity slider owns Escape and the monitor draft, so the
    # window-level Escape shortcut is released to the field first.
    gesture_active = Signal(bool)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        library: LutLibrary | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-lut-panel")
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._library = (
            default_lut_library()
            if library is None
            else library
        )
        if not isinstance(self._library, LutLibrary):
            raise TypeError("library must be a LutLibrary or None")
        self._projection: ClipLutProjection | None = None
        self._entries: tuple[LutLibraryItem, ...] | None = None
        self._selected: LutLibraryItem | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        title = QLabel(self.tr("Creative LUT"), self)
        title.setObjectName("movix-lut-title")
        layout.addWidget(title)

        self._current = QLabel(self.tr("No creative LUT applied"), self)
        self._current.setObjectName("movix-lut-current")
        self._current.setWordWrap(True)
        self._current.setMinimumWidth(0)
        layout.addWidget(self._current)

        intensity_row = QHBoxLayout()
        intensity_row.setContentsMargins(0, 0, 0, 0)
        intensity_row.setSpacing(4)
        intensity_caption = QLabel(self.tr("Intensity"), self)
        intensity_caption.setMinimumWidth(0)
        intensity_row.addWidget(intensity_caption)
        self._intensity_edit = QLineEdit(self)
        self._intensity_edit.setObjectName("movix-lut-intensity")
        self._intensity_edit.setAccessibleName(self.tr("LUT intensity"))
        self._intensity_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._intensity_edit.setMinimumWidth(64)
        self._intensity_edit.editingFinished.connect(self._commit_intensity)
        self._intensity_edit.textChanged.connect(self._preview_intensity)
        intensity_row.addWidget(self._intensity_edit)
        self._intensity_slider = _InspectorSliderField(
            self._intensity_edit,
            minimum=0.0,
            maximum=1.0,
            steps=_INTENSITY_STEPS,
            parent=self,
        )
        self._intensity_slider.slider.setObjectName("movix-lut-intensity-slider")
        self._intensity_slider.slider.setAccessibleName(
            self.tr("LUT intensity slider")
        )
        self._intensity_slider.gesture_cancelled.connect(
            self._on_intensity_cancelled
        )
        self._intensity_slider.gesture_changed.connect(
            self.gesture_active.emit
        )
        intensity_row.addWidget(self._intensity_slider, 1)
        layout.addLayout(intensity_row)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(4)
        self._reset_button = QPushButton(self.tr("Full strength"), self)
        self._reset_button.setObjectName("movix-lut-reset-intensity")
        self._reset_button.clicked.connect(self._reset_intensity)
        actions.addWidget(self._reset_button)
        self._remove_button = QPushButton(self.tr("Remove LUT"), self)
        self._remove_button.setObjectName("movix-lut-remove")
        self._remove_button.clicked.connect(self._remove)
        actions.addWidget(self._remove_button)
        layout.addLayout(actions)

        self._library_label = QLabel(self.tr("Available LUTs"), self)
        self._library_label.setObjectName("movix-lut-library-label")
        layout.addWidget(self._library_label)
        self._library_list = QListWidget(self)
        self._library_list.setObjectName("movix-lut-library")
        self._library_list.setAccessibleName(self.tr("Available LUTs"))
        self._library_list.setMinimumHeight(96)
        self._library_list.setMaximumHeight(160)
        self._library_list.currentItemChanged.connect(
            self._on_library_selection_changed
        )
        layout.addWidget(self._library_list)

        library_actions = QHBoxLayout()
        library_actions.setContentsMargins(0, 0, 0, 0)
        library_actions.setSpacing(4)
        self._apply_button = QPushButton(self.tr("Apply LUT"), self)
        self._apply_button.setObjectName("movix-lut-apply")
        self._apply_button.setProperty("movixAction", "primary")
        self._apply_button.clicked.connect(self._apply_selected)
        library_actions.addWidget(self._apply_button)
        self._import_button = QPushButton(self.tr("Import LUT…"), self)
        self._import_button.setObjectName("movix-lut-import")
        self._import_button.clicked.connect(self._import)
        library_actions.addWidget(self._import_button)
        layout.addLayout(library_actions)

        self._feedback = QLabel("", self)
        self._feedback.setObjectName("movix-lut-feedback")
        self._feedback.setWordWrap(True)
        self._feedback.setMinimumWidth(0)
        self._feedback.setVisible(False)
        layout.addWidget(self._feedback)

        self._set_persistent_enabled(False)
        self.setVisible(False)

    def showEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        # The library is read on first display only: a tab that never opens the
        # creative LUT page must not parse LUT files at startup.
        self._ensure_library()
        super().showEvent(event)  # type: ignore[arg-type]

    # -- observation ------------------------------------------------------

    def projection(self) -> ClipLutProjection | None:
        return self._projection

    def library_entries(self) -> tuple[LutLibraryItem, ...]:
        self._ensure_library()
        return self._entries or ()

    def library_names(self) -> tuple[str, ...]:
        self._ensure_library()
        return tuple(
            self._library_list.item(index).text()
            for index in range(self._library_list.count())
        )

    def selected_entry(self) -> LutLibraryItem | None:
        return self._selected

    def current_text(self) -> str:
        return self._current.text()

    def feedback_text(self) -> str:
        return self._feedback.text()

    def intensity_text(self) -> str:
        return self._intensity_edit.text()

    def is_apply_enabled(self) -> bool:
        return self._apply_button.isEnabled()

    def is_remove_enabled(self) -> bool:
        return self._remove_button.isEnabled()

    def is_intensity_enabled(self) -> bool:
        return self._intensity_edit.isEnabled()

    # -- projection -------------------------------------------------------

    def set_projection(self, projection: ClipLutProjection | None) -> None:
        if projection is not None and not isinstance(
            projection, ClipLutProjection
        ):
            raise TypeError("projection must be a ClipLutProjection or None")
        self._projection = projection
        if projection is None:
            self._current.setText(self.tr("No creative LUT applied"))
            self._intensity_edit.clear()
            self._set_persistent_enabled(False)
            self._show_feedback("")
            self._update_apply_enabled()
            self.setVisible(False)
            return
        self.setVisible(True)
        lut = projection.lut
        if lut is None:
            self._current.setText(
                self.tr("No creative LUT applied to {clip}").format(
                    clip=projection.clip_label
                )
            )
            self._intensity_edit.blockSignals(True)
            try:
                self._intensity_edit.setText("1")
            finally:
                self._intensity_edit.blockSignals(False)
        else:
            self._current.setText(
                self.tr("{name} — {percent}% intensity").format(
                    name=lut.name,
                    percent=_percent_label(lut.intensity),
                )
            )
            self._intensity_edit.blockSignals(True)
            try:
                self._intensity_edit.setText(
                    _fraction_text(lut.intensity)
                )
            finally:
                self._intensity_edit.blockSignals(False)
        self._intensity_slider.sync_from_editor()
        self._set_persistent_enabled(lut is not None and not projection.track_locked)
        self._remove_button.setEnabled(lut is not None and not projection.track_locked)
        if projection.track_locked:
            self._show_feedback(
                self.tr("The Clip Track is locked; unlock it to change the LUT.")
            )
        elif lut is not None and not projection.available:
            self._show_feedback(
                self.tr(
                    "The applied LUT content is not available in the library. "
                    "Apply another LUT or remove it."
                )
            )
        else:
            self._show_feedback("")
        self._update_apply_enabled()

    def set_feedback(self, text: str) -> None:
        self._show_feedback(text)

    def discard_drafts(self) -> None:
        """Revert the intensity field to the accepted value and end browsing."""

        self._intensity_slider.sync_from_editor()
        projection = self._projection
        if projection is not None:
            self.set_projection(projection)

    # -- library ----------------------------------------------------------

    def _ensure_library(self) -> None:
        """Load the browsing list once, on first use."""

        if self._entries is None:
            self.reload_library()

    def reload_library(self) -> None:
        """Re-read the library and rebuild the browsing list."""

        self._entries = build_lut_library_items(self._library)
        selected_id = None if self._selected is None else self._selected.lut_id
        self._library_list.blockSignals(True)
        try:
            self._library_list.clear()
            for entry in self._entries:
                item = QListWidgetItem(
                    f"{entry.name} ({entry.size}³)", self._library_list
                )
                item.setData(Qt.ItemDataRole.UserRole, entry.lut_id)
                if entry.lut_id == selected_id:
                    self._library_list.setCurrentItem(item)
        finally:
            self._library_list.blockSignals(False)
        if selected_id is not None:
            self._selected = next(
                (
                    entry
                    for entry in self._entries
                    if entry.lut_id == selected_id
                ),
                None,
            )
        else:
            self._selected = None
        self._update_apply_enabled()

    def select_library_entry(self, name: str) -> bool:
        """Select one browsable entry by display name (semantic entry point)."""

        self._ensure_library()
        for index in range(self._library_list.count()):
            item = self._library_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole) is None:
                continue
            entry = self._entry_for(item.data(Qt.ItemDataRole.UserRole))
            if entry is not None and entry.name == name:
                self._library_list.setCurrentItem(item)
                return True
        return False

    def clear_selection(self) -> None:
        self._library_list.setCurrentItem(None)

    # -- internals --------------------------------------------------------

    def _set_persistent_enabled(self, enabled: bool) -> None:
        self._intensity_edit.setEnabled(enabled)
        self._intensity_slider.set_enabled(enabled)
        self._reset_button.setEnabled(enabled)

    def _update_apply_enabled(self) -> None:
        projection = self._projection
        self._apply_button.setEnabled(
            projection is not None
            and not projection.track_locked
            and self._selected is not None
        )

    def _entry_for(self, lut_id: object) -> LutLibraryItem | None:
        return next(
            (
                entry
                for entry in (self._entries or ())
                if lut_id is not None and entry.lut_id == lut_id
            ),
            None,
        )

    def _show_feedback(self, text: str) -> None:
        self._feedback.setText(text)
        self._feedback.setVisible(bool(text))

    def _candidate_intensity(self) -> Fraction:
        projection = self._projection
        if projection is not None and projection.lut is not None:
            return projection.lut.intensity
        return Fraction(1)

    def _on_library_selection_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        projection = self._projection
        lut_id = None if current is None else current.data(
            Qt.ItemDataRole.UserRole
        )
        self._selected = self._entry_for(lut_id)
        self._update_apply_enabled()
        if projection is None or self._selected is None:
            self.candidate_previewed.emit(None)
            return
        reference = self._selected.reference(self._candidate_intensity())
        self.candidate_previewed.emit(
            MonitorVideoParameterDraft(projection.clip_id, lut=reference)
        )

    def _preview_intensity(self, _text: str) -> None:
        """Publish the uncommitted intensity so the monitor shows it live."""

        projection = self._projection
        if projection is None or projection.lut is None:
            return
        value = self._parse_intensity()
        if value is None:
            return
        self.candidate_previewed.emit(
            MonitorVideoParameterDraft(
                projection.clip_id,
                lut=projection.lut.with_intensity(value),
            )
        )

    def _parse_intensity(self) -> Fraction | None:
        value = _parse_fraction(self._intensity_edit.text())
        if value is None:
            return None
        if value < 0 or value > 1:
            return None
        return value

    def _commit_intensity(self) -> None:
        projection = self._projection
        if projection is None or projection.lut is None:
            return
        if projection.track_locked:
            return
        value = self._parse_intensity()
        if value is None:
            self._intensity_edit.setText(
                _fraction_text(projection.lut.intensity)
            )
            self._show_feedback(
                self.tr("Enter an exact intensity between 0 and 1.")
            )
            return
        if value == projection.lut.intensity:
            self._show_feedback("")
            return
        self._show_feedback("")
        self._intensity_edit.setText(_fraction_text(value))
        self.lut_applied.emit(projection.lut.with_intensity(value))
        self.candidate_previewed.emit(None)

    def _on_intensity_cancelled(self) -> None:
        self.candidate_previewed.emit(None)

    def _reset_intensity(self) -> None:
        projection = self._projection
        if projection is None or projection.lut is None:
            return
        if projection.lut.intensity == 1:
            return
        self._intensity_edit.setText("1")
        self.lut_applied.emit(projection.lut.with_intensity(Fraction(1)))
        self.candidate_previewed.emit(None)

    def _remove(self) -> None:
        projection = self._projection
        if projection is None or projection.lut is None:
            return
        self.lut_removed.emit(projection.clip_id)
        self.candidate_previewed.emit(None)

    def _apply_selected(self) -> None:
        projection = self._projection
        if projection is None or self._selected is None:
            return
        reference: ClipCreativeLut = self._selected.reference(
            self._candidate_intensity()
        )
        self.lut_applied.emit(reference)
        self.candidate_previewed.emit(None)

    def _import(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            self.tr("Import a creative LUT"),
            "",
            self.tr("Cube LUT (*.cube)"),
        )
        if not path:
            return
        try:
            self._library.import_file(path)
        except LutResourceError as error:
            self._show_feedback(
                self.tr("This LUT cannot be imported: {reason}").format(
                    reason=error.code
                )
            )
            return
        self._show_feedback("")
        self.reload_library()
