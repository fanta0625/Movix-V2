from __future__ import annotations

from .commands import HistoryEntry


class EditHistory:
    def __init__(self) -> None:
        self._entries: list[HistoryEntry] = []
        self._cursor = 0
        self._saved_cursor: int | None = 0

    @property
    def entries(self) -> tuple[HistoryEntry, ...]: return tuple(self._entries)
    @property
    def cursor(self) -> int: return self._cursor
    @property
    def saved_cursor(self) -> int | None: return self._saved_cursor
    @property
    def can_undo(self) -> bool: return self._cursor > 0
    @property
    def can_redo(self) -> bool: return self._cursor < len(self._entries)
    @property
    def is_dirty(self) -> bool: return self._saved_cursor is None or self._cursor != self._saved_cursor

    def record(self, entry: HistoryEntry) -> None:
        if self._cursor < len(self._entries):
            del self._entries[self._cursor:]
            if self._saved_cursor is not None and self._saved_cursor > self._cursor:
                self._saved_cursor = None
        self._entries.append(entry)
        self._cursor += 1

    def undo_entry(self) -> HistoryEntry | None:
        return self._entries[self._cursor - 1] if self.can_undo else None
    def redo_entry(self) -> HistoryEntry | None:
        return self._entries[self._cursor] if self.can_redo else None
    def complete_undo(self) -> None: self._cursor -= 1
    def complete_redo(self) -> None: self._cursor += 1
    def mark_saved(self) -> None: self._saved_cursor = self._cursor


__all__ = ['EditHistory']
