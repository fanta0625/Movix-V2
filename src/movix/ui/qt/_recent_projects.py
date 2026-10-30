"""Private application-level recent-project list owned by UI preferences.

The list is application presentation state, never Project truth: it is not part
of the Project document, history, dirty state or Export inputs. This module owns
ordering, retention and removal; the Qt Welcome page only projects it.
"""

from __future__ import annotations

import json
import weakref
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QCoreApplication, QSettings


_ORGANIZATION_NAME = "Movix"
_APPLICATION_NAME = "Movix"
_SETTINGS_KEY = "workspace/recent_projects"
_SCHEMA_VERSION = 1
MAX_RECENT_PROJECTS = 12
_MISSING = object()


class _SettingsLike(Protocol):
    """Minimal QSettings surface owned by this private adapter."""

    def value(self, key: str, default: object) -> object:
        ...

    def setValue(self, key: str, value: object) -> None:
        ...

    def remove(self, key: str) -> None:
        ...

    def sync(self) -> None:
        ...

    def status(self) -> QSettings.Status:
        ...


@dataclass(frozen=True, slots=True)
class _RecentProjectEntry:
    """One remembered exact project path."""

    path: str
    name: str
    last_opened: str

    @property
    def local_path(self) -> Path:
        return Path(self.path)


class _RecentProjectEntryState:
    """Availability of one remembered entry, resolved on projection."""

    AVAILABLE = "available"
    MISSING = "missing"
    UNREADABLE = "unreadable"


def _normalized_path(path: Path) -> str:
    if not isinstance(path, Path):
        path = Path(path)
    try:
        return str(path.resolve())
    except OSError:
        return str(path.absolute())


def _display_name(path: Path) -> str:
    """Return a never-empty label for one path."""

    stem = path.stem.strip()
    if stem:
        return stem
    name = path.name.strip()
    if name:
        return name
    return path.parent.name.strip() or "Project"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def record_entry(
    entries: tuple[_RecentProjectEntry, ...],
    path: Path,
    *,
    now: datetime | None = None,
) -> tuple[_RecentProjectEntry, ...]:
    """Return the list with ``path`` first, de-duplicated and bounded."""

    normalized = _normalized_path(path)
    entry = _RecentProjectEntry(
        path=normalized,
        name=_display_name(Path(normalized)),
        last_opened=_timestamp(_utc_now() if now is None else now),
    )
    kept = tuple(item for item in entries if item.path != normalized)
    return (entry, *kept)[:MAX_RECENT_PROJECTS]


def remove_entry(
    entries: tuple[_RecentProjectEntry, ...],
    path: Path,
) -> tuple[_RecentProjectEntry, ...]:
    normalized = _normalized_path(path)
    return tuple(item for item in entries if item.path != normalized)


def encode_entries(entries: tuple[_RecentProjectEntry, ...]) -> str:
    return json.dumps(
        {
            "version": _SCHEMA_VERSION,
            "projects": [
                {
                    "last_opened": item.last_opened,
                    "name": item.name,
                    "path": item.path,
                }
                for item in entries[:MAX_RECENT_PROJECTS]
            ],
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )


def decode_entries(serialized: object) -> tuple[_RecentProjectEntry, ...] | None:
    """Strictly decode the current shape; anything else reads as absent."""

    if not isinstance(serialized, str):
        return None
    try:
        payload = json.loads(serialized)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict) or set(payload) != {"projects", "version"}:
        return None
    version = payload["version"]
    if isinstance(version, bool) or version != _SCHEMA_VERSION:
        return None
    projects = payload["projects"]
    if not isinstance(projects, list):
        return None
    entries: list[_RecentProjectEntry] = []
    seen: set[str] = set()
    for item in projects:
        if not isinstance(item, dict) or set(item) != {
            "last_opened",
            "name",
            "path",
        }:
            return None
        raw_path = item["path"]
        raw_name = item["name"]
        raw_time = item["last_opened"]
        if (
            not isinstance(raw_path, str)
            or not raw_path.strip()
            or not isinstance(raw_name, str)
            or not isinstance(raw_time, str)
        ):
            return None
        try:
            moment = datetime.fromisoformat(raw_time)
        except ValueError:
            return None
        if moment.tzinfo is None:
            return None
        normalized = _normalized_path(Path(raw_path))
        if normalized in seen:
            continue
        seen.add(normalized)
        entries.append(
            _RecentProjectEntry(
                path=normalized,
                name=raw_name.strip() or _display_name(Path(normalized)),
                last_opened=_timestamp(moment),
            )
        )
    return tuple(entries[:MAX_RECENT_PROJECTS])


def _entry_state(entry: _RecentProjectEntry) -> str:
    """Resolve one entry without owning any Project or media truth."""

    try:
        path = entry.local_path
        if path.is_file():
            return _RecentProjectEntryState.AVAILABLE
        return _RecentProjectEntryState.MISSING
    except OSError:
        return _RecentProjectEntryState.UNREADABLE


class _RecentProjectsOwner:
    """Single application-private owner of the recent-project list."""

    def __init__(self, *, _settings: _SettingsLike | None = None) -> None:
        if _settings is None:
            _settings = QSettings(
                QSettings.Format.IniFormat,
                QSettings.Scope.UserScope,
                _ORGANIZATION_NAME,
                _APPLICATION_NAME,
            )
        self._settings: _SettingsLike = _settings
        self._entries: tuple[_RecentProjectEntry, ...] | None = None

    def entries(self) -> tuple[_RecentProjectEntry, ...]:
        if self._entries is None:
            self._entries = self._read()
        return self._entries

    def record(self, path: Path) -> tuple[_RecentProjectEntry, ...]:
        entries = record_entry(self.entries(), path)
        self._store(entries)
        return entries

    def remove(self, path: Path) -> tuple[_RecentProjectEntry, ...]:
        entries = remove_entry(self.entries(), path)
        self._store(entries)
        return entries

    def clear(self) -> None:
        self._store(())

    def _read(self) -> tuple[_RecentProjectEntry, ...]:
        try:
            self._settings.sync()
            if self._settings.status() != QSettings.Status.NoError:
                return ()
            decoded = decode_entries(self._settings.value(_SETTINGS_KEY, None))
        except Exception:
            return ()
        return () if decoded is None else decoded

    def _store(self, entries: tuple[_RecentProjectEntry, ...]) -> None:
        self._entries = entries
        previous = _MISSING
        try:
            previous = self._settings.value(_SETTINGS_KEY, None)
            self._settings.setValue(_SETTINGS_KEY, encode_entries(entries))
            self._settings.sync()
            if self._settings.status() != QSettings.Status.NoError:
                raise OSError("recent projects could not be synced")
        except Exception:
            self._restore(previous)

    def _restore(self, previous: object) -> None:
        try:
            if previous is _MISSING or previous is None:
                self._settings.remove(_SETTINGS_KEY)
            else:
                self._settings.setValue(_SETTINGS_KEY, previous)
            self._settings.sync()
        except Exception:
            pass


class _NullRecentProjectsOwner:
    """Safe default for direct non-application window construction."""

    def entries(self) -> tuple[_RecentProjectEntry, ...]:
        return ()

    def record(self, path: Path) -> tuple[_RecentProjectEntry, ...]:
        return ()

    def remove(self, path: Path) -> tuple[_RecentProjectEntry, ...]:
        return ()

    def clear(self) -> None:
        return None


_NULL_OWNER = _NullRecentProjectsOwner()
_OWNERS_BY_APPLICATION: weakref.WeakKeyDictionary[
    QCoreApplication,
    _RecentProjectsOwner | _NullRecentProjectsOwner,
] = weakref.WeakKeyDictionary()


def _bind_recent_projects(
    application: QCoreApplication,
    owner: _RecentProjectsOwner | _NullRecentProjectsOwner,
) -> None:
    _OWNERS_BY_APPLICATION[application] = owner


def _unbind_recent_projects(
    application: QCoreApplication,
    owner: _RecentProjectsOwner | _NullRecentProjectsOwner,
) -> None:
    try:
        if _OWNERS_BY_APPLICATION.get(application) is owner:
            del _OWNERS_BY_APPLICATION[application]
    except (KeyError, TypeError):
        pass


def _recent_projects_for_current_application() -> (
    _RecentProjectsOwner | _NullRecentProjectsOwner
):
    application = QCoreApplication.instance()
    if application is None:
        return _NULL_OWNER
    try:
        return _OWNERS_BY_APPLICATION.get(application, _NULL_OWNER)
    except TypeError:
        return _NULL_OWNER


def _create_recent_projects() -> _RecentProjectsOwner:
    return _RecentProjectsOwner()


__all__: list[str] = []
