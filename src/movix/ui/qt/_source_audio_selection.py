"""Q1-A ordered audio multi-selection control (``OPEN-087``).

Owner: ``movix.ui.qt``. This control is a **view** of the single per-tab session
owner (``movix.app.target_patch.TargetPatchSession``): it renders the ordered
placement selection and the viewed/edited stream, and emits two distinct
intents.

* choosing a stream in the view selector changes **only** the viewed/edited
  stream (the one whose Source In/Out the Source Monitor edits);
* toggling a stream button changes **only** the ordered placement selection.

The two actions are deliberately separate: a view action must never change the
default stream the placement selection depends on. The control never owns
session state, Project, history, dirty or revision.

Control combination: a standard ``QComboBox`` for the view and checkable
``QPushButton`` s for the selection, so a real mouse/keyboard semantic Driver can
drive both without opening a popup (the ``QComboBox`` popup is not driven here).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

try:
    from PySide6.QtCore import QSignalBlocker, Signal
    from PySide6.QtWidgets import (
        QComboBox,
        QHBoxLayout,
        QLayout,
        QLabel,
        QPushButton,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from ._source_control_strip import _SourceControlStrip

__all__ = ("SourceAudioSelectionControl",)


class SourceAudioSelectionControl(QWidget):
    """Ordered audio multi-select: view selector plus checkable stream buttons."""

    viewed_stream_changed = Signal(str)
    selection_toggled = Signal(str, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-source-audio-selection")
        self.setAccessibleName(self.tr("Audio source selection"))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        self._view_combo = QComboBox(self)
        self._view_combo.setObjectName("movix-source-patch-audio-view")
        self._view_combo.setAccessibleName(self.tr("Viewed audio stream"))
        self._view_combo.setMinimumWidth(80)
        self._view_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._view_combo.currentIndexChanged.connect(self._on_view_changed)
        # ``activated`` also fires when the user picks the item that is already
        # shown. Without it a Source whose first audio stream is preselected could
        # never be made the viewed/edited stream, and its sound would stay
        # unreachable without picking another stream first.
        self._view_combo.activated.connect(self._on_view_changed)
        layout.addWidget(self._view_combo)

        selection = QWidget(self)
        self._selection_layout = QHBoxLayout(selection)
        self._selection_layout.setContentsMargins(0, 0, 0, 0)
        self._selection_layout.setSpacing(4)
        self._selection_scroll = _SourceControlStrip(selection, self)
        self._selection_scroll.setObjectName("movix-source-audio-stream-list")
        layout.addWidget(self._selection_scroll, 1)
        self._selection_buttons: dict[str, QPushButton] = {}

        self._count_label = QLabel(self)
        self._count_label.setObjectName("movix-source-patch-audio-count")
        self._count_label.setAccessibleName(self.tr("Selected audio stream count"))
        self._count_label.setVisible(False)
        layout.addWidget(self._count_label)

        self.setVisible(False)

    # -- projection in ----------------------------------------------------
    def set_streams(
        self,
        options: Sequence[Any],
        selected_stream_ids: Sequence[str],
        viewed_stream_id: str | None,
        enabled: bool,
    ) -> None:
        """Render the ordered selection and the viewed stream.

        Repopulating never emits a user intent. Only when the candidate set
        changes are the buttons rebuilt; otherwise their check state is updated
        in place so focus is preserved.
        """

        stream_ids = tuple(option.stream_id for option in options)
        with QSignalBlocker(self._view_combo):
            self._view_combo.clear()
            for option in options:
                self._view_combo.addItem(
                    option.name or option.stream_id, option.stream_id
                )
            viewed_index = next(
                (
                    index
                    for index, stream_id in enumerate(stream_ids)
                    if stream_id == viewed_stream_id
                ),
                -1,
            )
            if viewed_index >= 0:
                self._view_combo.setCurrentIndex(viewed_index)
        self._view_combo.setEnabled(enabled)

        if tuple(self._selection_buttons) != stream_ids:
            for button in self._selection_buttons.values():
                self._selection_layout.removeWidget(button)
                button.deleteLater()
            self._selection_buttons.clear()
            for option in options:
                button = QPushButton(option.name or option.stream_id, self)
                button.setObjectName(
                    f"movix-source-patch-audio-select-{option.stream_id}"
                )
                button.setAccessibleName(
                    self.tr("Audio stream {0}").format(option.stream_id)
                )
                button.setCheckable(True)
                stream_id = option.stream_id
                button.toggled.connect(
                    lambda checked, sid=stream_id: (
                        self.selection_toggled.emit(sid, checked)
                    )
                )
                self._selection_layout.addWidget(button)
                self._selection_buttons[stream_id] = button

        selected = set(selected_stream_ids)
        for stream_id, button in self._selection_buttons.items():
            with QSignalBlocker(button):
                button.setChecked(stream_id in selected)
            button.setEnabled(enabled)
        self._update_count(len(selected & set(stream_ids)))
        self.setVisible(len(stream_ids) > 1)

    def selection_button(self, stream_id: str) -> QPushButton | None:
        return self._selection_buttons.get(stream_id)

    def view_combo(self) -> QComboBox:
        return self._view_combo

    def count_text(self) -> str:
        return self._count_label.text() if self._count_label.isVisible() else ""

    # -- intents ----------------------------------------------------------
    def _on_view_changed(self, index: int) -> None:
        stream_id = self._view_combo.itemData(index)
        if isinstance(stream_id, str) and stream_id:
            self.viewed_stream_changed.emit(stream_id)

    def _update_count(self, count: int) -> None:
        if count <= 0:
            self._count_label.setVisible(False)
            return
        self._count_label.setText(self.tr("{0} selected").format(count))
        self._count_label.setVisible(True)
