"""Private read-only History surface for one tab's Project editing history.

The panel projects the already-observed history metadata: every committed entry
in commit order, with the cursor that separates the applied entries from the
redoable ones. It owns no Project, no history and no command: it cannot jump,
because jumping would be a second writer path over the session's own undo/redo.
"""

from __future__ import annotations

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import (
        QDialog,
        QDialogButtonBox,
        QHBoxLayout,
        QLabel,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:  # pragma: no cover - environment guard
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

class _HistoryDialog(QDialog):
    """Show every history entry of the current tab, newest first."""

    def __init__(
        self,
        history: object,
        parent: QWidget | None = None,
    ) -> None:
        # The observation is read through its attributes: this presentation
        # module stays inside the documented UI dependency edge and never
        # imports the editing facade.
        if not hasattr(history, "entries") or not hasattr(history, "cursor"):
            raise TypeError("history must be a ProjectHistoryObservation")
        super().__init__(parent)
        self.history = history
        self.setObjectName("movix-history-dialog")
        title = self.tr("History")
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        self.setModal(True)
        self.setMinimumSize(520, 360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)

        self.summary = QLabel("", self)
        self.summary.setObjectName("movix-history-summary")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

        self.entries = _HistoryEntryTree(self)
        layout.addWidget(self.entries, 1)

        buttons = QDialogButtonBox(self)
        close_button = buttons.addButton(
            self.tr("Close"), QDialogButtonBox.ButtonRole.RejectRole
        )
        close_button.setObjectName("movix-history-close")
        close_button.setProperty("movixAction", "secondary")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._project(history)

    def _project(self, history: object) -> None:
        applied = history.cursor
        self.summary.setText(
            self.tr("{applied} applied · {redoable} redoable").format(
                applied=applied,
                redoable=max(0, len(history.entries) - applied),
            )
        )
        self.entries.clear()
        # Newest first: the entry an Undo would take back is the top row.
        for index in range(len(history.entries) - 1, -1, -1):
            entry = history.entries[index]
            row = QTreeWidgetItem(self.entries)
            row.setText(0, str(index + 1))
            row.setText(1, entry.name)
            row.setText(
                2,
                self.tr("Applied") if index < applied else self.tr("Redoable"),
            )
            row.setToolTip(1, "\n".join(entry.impact_summary))
            row.setData(0, Qt.ItemDataRole.UserRole, entry.entry_id)
        self.entries.setColumnWidth(0, 44)
        self.entries.setColumnWidth(1, 300)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)


class _HistoryEntryTree(QTreeWidget):
    """One row per committed entry; selection is read-only."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("movix-history-entries")
        self.setAccessibleName(self.tr("Project history entries"))
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setColumnCount(3)
        self.setHeaderLabels(
            (self.tr("#"), self.tr("Entry"), self.tr("State"))
        )


__all__: list[str] = []
