"""User-scoped favorite media resources (Media Asset Requirements MA-UC-001).

Owner: ``movix.app``. Favorites are **user resource organization state**, never
Project content: they do not enter the Project, editing history, dirty state,
revision, Save/Reopen, recovery candidates or the Export plan, and they never
copy or move a media file.

Identity and path policy
------------------------
One favorite is keyed by the Core ``LocalSemanticMediaTarget``
``normalized_absolute_path`` string of the admitted media. That value is already
absolute and normalized by Core, so two assets with the same display name but
different locations stay distinct, the same file referenced by several Projects
maps to one favorite, and nothing here guesses, lowercases or resolves a path
itself. The owner never touches the file system entry; a missing file stays a
favorite and the Media Panel's own observation reports it as unavailable.

Storage
-------
The owner persists one small JSON document at a caller-provided path. The Qt
composition root supplies the per-user application-data location; tests supply a
temporary path. Writes are atomic (temp file + ``os.replace``) and a failed
write leaves the in-memory set intact while reporting a typed status, so a
read-only or full disk never corrupts the previous file. An unreadable or
unknown-schema file is reported and never overwritten by the load itself. The
document has no cloud, account or UniCut dependency.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

MEDIA_FAVORITES_SCHEMA = "movix.media_favorites.v0.1"

_KIND_MEDIA = "media"
_FIELDS = {"schema", "favorites"}
_ENTRY_FIELDS = {"resource_key", "kind"}

MEDIA_FAVORITES_SAVE_FAILED = "media_favorites_save_failed"
MEDIA_FAVORITES_UNREADABLE = "media_favorites_unreadable"
MEDIA_FAVORITES_PATH_UNAVAILABLE = "media_favorites_path_unavailable"


def _require_resource_key(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("resource_key must be a non-empty string")
    if any(character in value for character in ("\x00", "\n", "\r")):
        raise ValueError("resource_key must not contain control characters")
    return value


@dataclass(frozen=True, slots=True)
class MediaFavoritesStatus:
    """Last persistence outcome of the owner (never Project state)."""

    path: Path | None
    available: bool
    error_code: str | None = None

    @property
    def is_persistent(self) -> bool:
        return self.available and self.path is not None


class MediaFavoritesOwner:
    """Own the favorite media resource keys and their small persistent file."""

    def __init__(self, path: Path | str | None, *, load: bool = True) -> None:
        self._status = MediaFavoritesStatus(
            path=None if path is None else Path(path),
            available=path is not None,
            error_code=(
                None if path is not None else MEDIA_FAVORITES_PATH_UNAVAILABLE
            ),
        )
        self._favorites: set[str] = set()
        if load and self._status.path is not None:
            self._load()

    @property
    def status(self) -> MediaFavoritesStatus:
        return self._status

    def favorites(self) -> frozenset[str]:
        """Return an immutable snapshot of the favorite resource keys."""

        return frozenset(self._favorites)

    def is_favorite(self, resource_key: object) -> bool:
        try:
            key = _require_resource_key(resource_key)
        except ValueError:
            return False
        return key in self._favorites

    def add(self, resource_key: object) -> bool:
        """Add one favorite; returns whether the set changed."""

        key = _require_resource_key(resource_key)
        if key in self._favorites:
            return False
        self._favorites.add(key)
        self._persist()
        return True

    def remove(self, resource_key: object) -> bool:
        """Remove one favorite without touching the media file or references."""

        key = _require_resource_key(resource_key)
        if key not in self._favorites:
            return False
        self._favorites.discard(key)
        self._persist()
        return True

    def toggle(self, resource_key: object) -> bool:
        """Toggle one favorite and return whether it is now favorited."""

        key = _require_resource_key(resource_key)
        if key in self._favorites:
            self.remove(key)
            return False
        self.add(key)
        return True

    def relocate(self, old_key: object, new_key: object) -> bool:
        """Re-identify one favorite after an explicit user relink.

        A relocation only happens when the caller proved the new media is the
        accepted replacement for the old one; nothing here matches files by
        name, size or timestamp. The old key is removed and the new key added in
        one persisted state, and an unrelated/absent old key changes nothing.
        """

        previous = _require_resource_key(old_key)
        replacement = _require_resource_key(new_key)
        if previous == replacement:
            return False
        if previous not in self._favorites:
            return False
        self._favorites.discard(previous)
        self._favorites.add(replacement)
        self._persist()
        return True

    def save(self) -> bool:
        """Persist the current set; returns whether the file is now current."""

        return self._persist()

    def _persist(self) -> bool:
        path = self._status.path
        if path is None:
            self._status = MediaFavoritesStatus(
                None, False, MEDIA_FAVORITES_PATH_UNAVAILABLE
            )
            return False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            document = {
                "schema": MEDIA_FAVORITES_SCHEMA,
                "favorites": [
                    {"resource_key": key, "kind": _KIND_MEDIA}
                    for key in sorted(self._favorites)
                ],
            }
            temporary = path.with_name(path.name + ".tmp")
            temporary.write_text(
                json.dumps(
                    document,
                    ensure_ascii=False,
                    allow_nan=False,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            os.replace(temporary, path)
        except OSError:
            self._status = MediaFavoritesStatus(
                path, False, MEDIA_FAVORITES_SAVE_FAILED
            )
            return False
        self._status = MediaFavoritesStatus(path, True, None)
        return True

    def _load(self) -> None:
        path = self._status.path
        assert path is not None
        if not path.exists():
            return
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            self._status = MediaFavoritesStatus(
                path, False, MEDIA_FAVORITES_UNREADABLE
            )
            return
        if (
            not isinstance(document, dict)
            or set(document) != _FIELDS
            or document.get("schema") != MEDIA_FAVORITES_SCHEMA
            or not isinstance(document.get("favorites"), list)
        ):
            self._status = MediaFavoritesStatus(
                path, False, MEDIA_FAVORITES_UNREADABLE
            )
            return
        keys: set[str] = set()
        for entry in document["favorites"]:
            if (
                not isinstance(entry, dict)
                or set(entry) != _ENTRY_FIELDS
                or entry.get("kind") != _KIND_MEDIA
                or not isinstance(entry.get("resource_key"), str)
                or not entry["resource_key"]
            ):
                self._status = MediaFavoritesStatus(
                    path, False, MEDIA_FAVORITES_UNREADABLE
                )
                self._favorites.clear()
                return
            keys.add(entry["resource_key"])
        self._favorites = keys
        self._status = MediaFavoritesStatus(path, True, None)


__all__ = [
    "MEDIA_FAVORITES_PATH_UNAVAILABLE",
    "MEDIA_FAVORITES_SAVE_FAILED",
    "MEDIA_FAVORITES_SCHEMA",
    "MEDIA_FAVORITES_UNREADABLE",
    "MediaFavoritesOwner",
    "MediaFavoritesStatus",
]
