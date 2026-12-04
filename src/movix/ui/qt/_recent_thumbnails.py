"""Private first-picture thumbnails for the Welcome recent-project tiles.

A remembered project path carries no picture of its own, so the tile borrows the
Sequence's persisted cover frame: the one image the Project already published
for itself. Reading is bounded and cached by the file's own stat identity, and
every failure (missing file, no cover, unreadable image) is a plain "no
picture" instead of an error the Welcome page would have to report.
"""

from __future__ import annotations

from pathlib import Path

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
except ModuleNotFoundError as error:  # pragma: no cover - environment guard
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import CoverFrameStore
from movix.core import CoreError, Project


_CACHE_LIMIT = 24


class _RecentThumbnailSource:
    """Resolve one small cover picture per remembered project path."""

    def __init__(self, store: CoverFrameStore | None) -> None:
        if store is not None and not isinstance(store, CoverFrameStore):
            raise TypeError("store must be a CoverFrameStore or None")
        self._store = store
        # path -> (stat identity, pixmap or None). A changed file misses.
        self._cache: dict[str, tuple[tuple[int, int], QPixmap | None]] = {}

    def thumbnail(self, path: Path, *, width: int = 320) -> QPixmap | None:
        """Return the tile picture, or ``None`` when there is nothing to show."""

        if width <= 0:
            raise ValueError("width must be positive")
        key = str(path)
        try:
            stat = path.stat()
        except OSError:
            self._cache.pop(key, None)
            return None
        identity = (int(stat.st_mtime_ns), int(stat.st_size))
        cached = self._cache.get(key)
        if cached is not None and cached[0] == identity:
            return cached[1]
        pixmap = None if self._store is None else self._resolve(path, width)
        self._cache[key] = (identity, pixmap)
        while len(self._cache) > _CACHE_LIMIT:
            self._cache.pop(next(iter(self._cache)))
        return pixmap

    def _resolve(self, path: Path, width: int) -> QPixmap | None:
        try:
            project = Project.load_json(str(path))
        except (OSError, ValueError, CoreError):
            return None
        cover = getattr(project.sequence, "cover_frame", None)
        if cover is None:
            return None
        try:
            payload = self._store.read(
                cover.image_sha256, cover.image_width, cover.image_height
            )
        except (OSError, ValueError):
            return None
        pixmap = QPixmap()
        if not pixmap.loadFromData(payload, "PNG"):
            return None
        scaled = pixmap.scaledToWidth(
            width, Qt.TransformationMode.SmoothTransformation
        )
        return scaled if not scaled.isNull() else None


__all__: list[str] = []
