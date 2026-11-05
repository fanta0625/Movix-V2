"""Private Qt display models for the Timeline Quick leaf.

These models are the display projection of the single accepted immutable
render envelope. They own no Project, edit, media or acceptance truth: the
adapter fills them from the accepted envelope and every write is a
row/role-level update so Qt Quick keeps existing card and sample delegates
(and therefore existing ``Image`` items) alive across unrelated publishes.
"""

from __future__ import annotations

try:
    from PySide6.QtCore import (
        Property,
        QAbstractListModel,
        QModelIndex,
        QObject,
        Qt,
        Signal,
        Slot,
    )
except ModuleNotFoundError as error:  # pragma: no cover - import guard
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Timeline viewer."
        ) from error
    raise


def _contiguous_ranges(indices: list[int]) -> list[tuple[int, int]]:
    """Group ascending row indices into (start, count) contiguous runs."""

    if not indices:
        return []
    ordered = sorted(indices)
    ranges: list[tuple[int, int]] = []
    start = ordered[0]
    end = ordered[0]
    for value in ordered[1:]:
        if value == end + 1:
            end = value
            continue
        ranges.append((start, end - start + 1))
        start = end = value
    ranges.append((start, end - start + 1))
    return ranges


def _common_key_subsequence(
    previous: list[str], current: list[str]
) -> set[str]:
    """Keys kept in place by one longest-common-subsequence reconciliation.

    Only keys on the LCS are left untouched; every other key becomes one
    remove + one insert, which keeps the maximum number of existing rows (and
    therefore delegates) for any insert/delete/reorder combination.
    """

    # Scrolling adds/removes boundary samples without reordering the overlap.
    # Ready deliveries likewise change roles, not keys. Avoid the quadratic
    # matrix for these hot paths (waveform lanes can contain 1024 cells).
    common = set(previous).intersection(current)
    previous_common = [key for key in previous if key in common]
    current_common = [key for key in current if key in common]
    if previous_common == current_common:
        return common

    rows = len(previous)
    columns = len(current)
    lengths = [[0] * (columns + 1) for _ in range(rows + 1)]
    for row in range(rows - 1, -1, -1):
        for column in range(columns - 1, -1, -1):
            if previous[row] == current[column]:
                lengths[row][column] = lengths[row + 1][column + 1] + 1
            else:
                lengths[row][column] = max(
                    lengths[row + 1][column],
                    lengths[row][column + 1],
                )
    kept: set[str] = set()
    row = 0
    column = 0
    while row < rows and column < columns:
        if previous[row] == current[column]:
            kept.add(previous[row])
            row += 1
            column += 1
        elif lengths[row + 1][column] >= lengths[row][column + 1]:
            row += 1
        else:
            column += 1
    return kept


class _TimelineKeyedRows:
    """Shared keyed-row reconciliation for the private Qt list models.

    This is a mixin, not a QObject: it only needs the concrete model's
    ``_row_store`` and ``_key_role`` plus ``begin*/end*/dataChanged``.
    """

    def _row_store(self) -> list[dict[int, object]]:
        raise NotImplementedError

    def _key_role(self) -> int:
        raise NotImplementedError

    def apply_keyed_rows(self, current: list[dict[int, object]]) -> bool:
        """Reconcile keyed rows without touching retained row identities.

        Removed keys become removeRows, added keys become insertRows (in their
        final position relative to the retained rows), and retained keys whose
        role values changed emit ``dataChanged`` for only the changed roles.
        Returns True when anything changed.
        """

        rows = self._row_store()
        key_role = self._key_role()
        previous_keys = [str(row[key_role]) for row in rows]
        current_keys = [str(row[key_role]) for row in current]
        if previous_keys == current_keys and rows == current:
            return False
        kept = _common_key_subsequence(previous_keys, current_keys)

        for start, count in reversed(
            _contiguous_ranges(
                [
                    index
                    for index, key in enumerate(previous_keys)
                    if key not in kept
                ]
            )
        ):
            self.beginRemoveRows(QModelIndex(), start, start + count - 1)
            del rows[start : start + count]
            self.endRemoveRows()

        cursor = 0
        while cursor < len(current):
            row = current[cursor]
            key = str(row[key_role])
            if key in kept:
                if str(rows[cursor][key_role]) != key:
                    raise ValueError("retained row order drifted")
                cursor += 1
                continue
            end = cursor + 1
            while end < len(current) and str(current[end][key_role]) not in kept:
                end += 1
            self.beginInsertRows(QModelIndex(), cursor, end - 1)
            rows[cursor:cursor] = current[cursor:end]
            self.endInsertRows()
            cursor = end

        desired_by_key = {str(row[key_role]): row for row in current}
        for index, row in enumerate(rows):
            desired = desired_by_key[str(row[key_role])]
            changed = [
                role
                for role, value in desired.items()
                if role != key_role and row.get(role) != value
            ]
            if not changed:
                continue
            for role in changed:
                row[role] = desired[role]
            self.dataChanged.emit(
                self.index(index, 0),
                self.index(index, 0),
                changed,
            )
        return True


class _TimelineCardsModel(_TimelineKeyedRows, QAbstractListModel):
    """Stable opaque card identity list for the Timeline card ``Repeater``.

    Insert/remove/reorder emit row notifications instead of a model reset, so
    dropping, deleting or reordering Clips never recreates more card delegates
    than the LCS reconciliation requires.
    """

    CardKeyRole = Qt.ItemDataRole.UserRole + 1

    countChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._keys: list[str] = []

    def _key_role(self) -> int:
        return self.CardKeyRole

    def roleNames(self) -> dict[int, bytes]:
        return {self.CardKeyRole: b"cardKey"}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._keys)

    def data(self, index: QModelIndex, role: int = 0) -> object:
        if (
            role != self.CardKeyRole
            or not index.isValid()
            or not 0 <= index.row() < len(self._keys)
        ):
            return None
        return self._keys[index.row()]

    def set_keys(self, keys: object) -> None:
        current = [str(key) for key in keys]
        if current == self._keys:
            return
        previous = list(self._keys)
        kept = _common_key_subsequence(previous, current)
        for start, count in reversed(
            _contiguous_ranges(
                [
                    index
                    for index, key in enumerate(previous)
                    if key not in kept
                ]
            )
        ):
            self.beginRemoveRows(QModelIndex(), start, start + count - 1)
            del self._keys[start : start + count]
            self.endRemoveRows()
        cursor = 0
        for key in current:
            if key in kept:
                if self._keys[cursor] != key:
                    raise ValueError("retained card order drifted")
                cursor += 1
                continue
            self.beginInsertRows(QModelIndex(), cursor, cursor)
            self._keys.insert(cursor, key)
            self.endInsertRows()
            cursor += 1
        self.countChanged.emit()

    def _card_count(self) -> int:
        return len(self._keys)

    cardCount = Property(int, _card_count, notify=countChanged)

    @Slot(result=int)
    def count(self) -> int:
        return len(self._keys)

    @Slot(result=list)
    def keys(self) -> list[str]:
        return list(self._keys)


class _TimelineFilmstripSamplesModel(_TimelineKeyedRows, QAbstractListModel):
    """Incremental filmstrip sample rows for one opaque card.

    Rows are keyed by the projection's stable ``sample_key``. A pending->ready
    transition, a geometry change or a media-token change updates only the
    affected roles of the existing row, so the QML sample delegate (and its
    ``Image`` item) is never destroyed while the sample is still planned.
    """

    SampleKeyRole = Qt.ItemDataRole.UserRole + 1
    TokenRole = Qt.ItemDataRole.UserRole + 2
    StateRole = Qt.ItemDataRole.UserRole + 3
    XRole = Qt.ItemDataRole.UserRole + 4
    WidthRole = Qt.ItemDataRole.UserRole + 5
    SourceRole = Qt.ItemDataRole.UserRole + 6

    readyChanged = Signal()
    contentChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[int, object]] = []
        self._content_serial = 0

    def _row_store(self) -> list[dict[int, object]]:
        return self._rows

    def _key_role(self) -> int:
        return self.SampleKeyRole

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.SampleKeyRole: b"sampleKey",
            self.TokenRole: b"sampleToken",
            self.StateRole: b"sampleState",
            self.XRole: b"sampleX",
            self.WidthRole: b"sampleWidth",
            self.SourceRole: b"sampleSource",
        }

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index: QModelIndex, role: int = 0) -> object:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        return self._rows[index.row()].get(role)

    def _has_ready(self) -> bool:
        return any(
            row.get(self.StateRole) in {"preview", "ready"}
            for row in self._rows
        )

    def _sample_count(self) -> int:
        return len(self._rows)

    def _content_serial_value(self) -> int:
        return self._content_serial

    hasReady = Property(bool, _has_ready, notify=readyChanged)
    sampleCount = Property(int, _sample_count, notify=contentChanged)
    contentSerial = Property(
        int, _content_serial_value, notify=contentChanged
    )

    def set_samples(self, samples: object) -> None:
        current = [
            {
                self.SampleKeyRole: str(sample.get("sampleKey", "")),
                self.TokenRole: str(sample.get("token", "")),
                self.StateRole: str(sample.get("state", "pending")),
                self.XRole: float(sample.get("x", 0.0)),
                self.WidthRole: float(sample.get("width", 0.0)),
                self.SourceRole: str(sample.get("source", "")),
            }
            for sample in samples
        ]
        if current == self._rows:
            return
        had_ready = self._has_ready()
        self._content_serial += 1
        self.apply_keyed_rows(current)
        self.contentChanged.emit()
        if self._has_ready() != had_ready:
            self.readyChanged.emit()

    @Slot(int, result=str)
    def sampleKey(self, row: int) -> str:
        if not 0 <= row < len(self._rows):
            return ""
        return str(self._rows[row].get(self.SampleKeyRole, ""))

    @Slot(result=int)
    def count(self) -> int:
        return len(self._rows)

    @Slot(int, result=str)
    def rowSummary(self, row: int) -> str:
        if not 0 <= row < len(self._rows):
            return ""
        entry = self._rows[row]
        return "{}:{}:{}".format(
            entry.get(self.StateRole, ""),
            _format_number(entry.get(self.XRole)),
            _format_number(entry.get(self.WidthRole)),
        )


class _TimelineWaveformSamplesModel(_TimelineKeyedRows, QAbstractListModel):
    """Incremental waveform peak rows for one opaque card.

    Rows are keyed by the projection's stable ``sample_key``. A pending->ready
    transition, a geometry change or a peak update only touches the affected
    roles, so the waveform delegate is never destroyed while the cell is still
    planned.
    """

    SampleKeyRole = Qt.ItemDataRole.UserRole + 1
    StateRole = Qt.ItemDataRole.UserRole + 2
    XRole = Qt.ItemDataRole.UserRole + 3
    WidthRole = Qt.ItemDataRole.UserRole + 4
    MinRole = Qt.ItemDataRole.UserRole + 5
    MaxRole = Qt.ItemDataRole.UserRole + 6
    LaneIndexRole = Qt.ItemDataRole.UserRole + 7
    LaneCountRole = Qt.ItemDataRole.UserRole + 8

    readyChanged = Signal()
    contentChanged = Signal()
    waveformLayoutChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[int, object]] = []
        self._content_serial = 0
        self._layout = "full"
        self._mode = "detailed"

    def _row_store(self) -> list[dict[int, object]]:
        return self._rows

    def _key_role(self) -> int:
        return self.SampleKeyRole

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.SampleKeyRole: b"sampleKey",
            self.StateRole: b"sampleState",
            self.XRole: b"sampleX",
            self.WidthRole: b"sampleWidth",
            self.MinRole: b"sampleMin",
            self.MaxRole: b"sampleMax",
            self.LaneIndexRole: b"sampleLaneIndex",
            self.LaneCountRole: b"sampleLaneCount",
        }

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index: QModelIndex, role: int = 0) -> object:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        return self._rows[index.row()].get(role)

    def _has_ready(self) -> bool:
        return any(row.get(self.StateRole) == "ready" for row in self._rows)

    def _sample_count(self) -> int:
        return len(self._rows)

    def _lane_count(self) -> int:
        if not self._rows:
            return 1
        return max(
            int(row.get(self.LaneCountRole, 1)) for row in self._rows
        )

    def _content_serial_value(self) -> int:
        return self._content_serial

    hasReady = Property(bool, _has_ready, notify=readyChanged)
    sampleCount = Property(int, _sample_count, notify=contentChanged)
    laneCount = Property(int, _lane_count, notify=contentChanged)
    contentSerial = Property(
        int, _content_serial_value, notify=contentChanged
    )
    layout = Property(str, lambda self: self._layout, notify=waveformLayoutChanged)
    mode = Property(str, lambda self: self._mode, notify=waveformLayoutChanged)

    def set_layout(self, layout: str, mode: str) -> None:
        if layout == self._layout and mode == self._mode:
            return
        self._layout = str(layout)
        self._mode = str(mode)
        self.waveformLayoutChanged.emit()

    def _reuse_scrolled_rows(self, current: list[dict[int, object]]) -> bool:
        """Recycle departed edge rows while keeping overlapping rows alive."""

        rows = self._rows
        if not rows or len(rows) != len(current):
            return False
        role = self.SampleKeyRole
        previous_keys = [row[role] for row in rows]
        current_keys = [row[role] for row in current]
        if previous_keys == current_keys:
            return False
        count = len(rows)
        if current_keys[0] in previous_keys:
            shift = previous_keys.index(current_keys[0])
            if not shift or previous_keys[shift:] != current_keys[:-shift]:
                return False
            first, last, destination = 0, shift - 1, count
            rotated = rows[shift:] + rows[:shift]
        elif previous_keys[0] in current_keys:
            shift = current_keys.index(previous_keys[0])
            if not shift or previous_keys[:-shift] != current_keys[shift:]:
                return False
            first, last, destination = count - shift, count - 1, 0
            rotated = rows[-shift:] + rows[:-shift]
        else:
            return False
        if not self.beginMoveRows(
            QModelIndex(), first, last, QModelIndex(), destination
        ):
            return False
        rows[:] = rotated
        self.endMoveRows()
        for index, desired in enumerate(current):
            changed = [
                key for key, value in desired.items()
                if rows[index].get(key) != value
            ]
            if changed:
                rows[index] = desired
                self.dataChanged.emit(
                    self.index(index, 0), self.index(index, 0), changed
                )
        return True

    def apply_keyed_rows(self, current: list[dict[int, object]]) -> bool:
        if self._reuse_scrolled_rows(current):
            return True
        return super().apply_keyed_rows(current)

    def set_samples(self, samples: object) -> None:
        current = [
            {
                self.SampleKeyRole: str(sample.get("sampleKey", "")),
                self.StateRole: str(sample.get("state", "pending")),
                self.XRole: float(sample.get("x", 0.0)),
                self.WidthRole: float(sample.get("width", 0.0)),
                self.MinRole: float(sample.get("minimum", 0.0)),
                self.MaxRole: float(sample.get("maximum", 0.0)),
                self.LaneIndexRole: int(sample.get("laneIndex", 0)),
                self.LaneCountRole: int(sample.get("laneCount", 1)),
            }
            for sample in samples
        ]
        if current == self._rows:
            return
        had_ready = self._has_ready()
        self._content_serial += 1
        self.apply_keyed_rows(current)
        self.contentChanged.emit()
        if self._has_ready() != had_ready:
            self.readyChanged.emit()

    @Slot(int, result=str)
    def sampleKey(self, row: int) -> str:
        if not 0 <= row < len(self._rows):
            return ""
        return str(self._rows[row].get(self.SampleKeyRole, ""))

    @Slot(result=int)
    def count(self) -> int:
        return len(self._rows)

    @Slot(int, result=str)
    def rowSummary(self, row: int) -> str:
        if not 0 <= row < len(self._rows):
            return ""
        entry = self._rows[row]
        return "{}:{}:{}".format(
            entry.get(self.StateRole, ""),
            _format_number(entry.get(self.MinRole)),
            _format_number(entry.get(self.MaxRole)),
        )


def _format_number(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


__all__: list[str] = []
