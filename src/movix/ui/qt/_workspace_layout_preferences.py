"""Private versioned QSettings adapter for application-level layout state."""

from __future__ import annotations

import json
import math
import weakref
from dataclasses import dataclass, replace
from typing import Protocol

from PySide6.QtCore import QCoreApplication, QSettings


_ORGANIZATION_NAME = "Movix"
_APPLICATION_NAME = "Movix"
_SETTINGS_KEY = "workspace/layout_preferences"
_SCHEMA_VERSION = 4
_DEFAULT_MEDIA_RATIO = 0.28
_DEFAULT_TASK_LAYOUT = "edit"
_TASK_LAYOUT_MAX_LENGTH = 32
_MISSING = object()


class _SettingsLike(Protocol):
    """Minimal QSettings surface owned by the private adapter."""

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
class _WorkspaceLayoutPreferenceRecord:
    version: int
    root_ratio: float
    root_last_visible_ratio: float
    dock_ratio: float
    dock_manual_collapsed: bool
    dock_last_visible_ratio: float
    ai_ratio: float
    ai_manual_collapsed: bool
    ai_last_visible_ratio: float
    media_ratio: float
    task_layout: str = _DEFAULT_TASK_LAYOUT


class _WorkspaceLayoutPreferencesCodec:
    """Encode the small, explicit application-private preference record."""

    @staticmethod
    def encode(record: _WorkspaceLayoutPreferenceRecord) -> str:
        if record.version == 3:
            # In-memory v3 records (legacy callers and fixtures) upgrade to the
            # current shape; only the current version is ever written.
            record = replace(
                record,
                version=_SCHEMA_VERSION,
                task_layout=_DEFAULT_TASK_LAYOUT,
            )
        if record.version != _SCHEMA_VERSION:
            raise ValueError("unsupported workspace layout preference version")
        payload = {
            "root": {
                "last_visible_ratio": _require_ratio(
                    record.root_last_visible_ratio
                ),
                "ratio": _require_ratio(record.root_ratio),
            },
            "task_layout": _require_task_layout(record.task_layout),
            "upper": {
                "ai": {
                    "last_visible_ratio": _require_ratio(
                        record.ai_last_visible_ratio
                    ),
                    "manual_collapsed": _require_bool(
                        record.ai_manual_collapsed
                    ),
                    "ratio": _require_ratio(record.ai_ratio),
                },
                "dock": {
                    "last_visible_ratio": _require_ratio(
                        record.dock_last_visible_ratio
                    ),
                    "manual_collapsed": _require_bool(
                        record.dock_manual_collapsed
                    ),
                    "ratio": _require_ratio(record.dock_ratio),
                },
                "media": {
                    "ratio": _require_ratio(record.media_ratio),
                },
            },
            "version": record.version,
        }
        return json.dumps(
            payload,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        )

    @staticmethod
    def decode(serialized: object) -> _WorkspaceLayoutPreferenceRecord | None:
        if not isinstance(serialized, str):
            return None
        try:
            payload = json.loads(serialized)
        except (TypeError, ValueError):
            return None
        return _decode_payload(payload)


def _decode_payload(payload: object) -> _WorkspaceLayoutPreferenceRecord | None:
    """Decode strict legacy migration input or the current v4 shape."""

    if not isinstance(payload, dict):
        return None
    version = payload.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        return None
    if version == 2:
        if set(payload) != {"root", "upper", "version"}:
            return None
        return _decode_v2_payload(payload)
    if version == 3:
        # v3 carried no task layout; it opens as the default built-in one.
        if set(payload) != {"root", "upper", "version"}:
            return None
        return _decode_sizes_payload(
            payload, version=3, task_layout=_DEFAULT_TASK_LAYOUT
        )
    if version != _SCHEMA_VERSION:
        return None
    if set(payload) != {"root", "task_layout", "upper", "version"}:
        return None
    task_layout = payload["task_layout"]
    if not _task_layout_is_valid(task_layout):
        return None
    return _decode_sizes_payload(
        payload, version=version, task_layout=task_layout
    )


def _decode_sizes_payload(
    payload: dict[object, object],
    *,
    version: int,
    task_layout: str,
) -> _WorkspaceLayoutPreferenceRecord | None:
    """Decode the shared v3/v4 splitter size shape."""

    root = payload["root"]
    if not isinstance(root, dict) or set(root) != {
        "last_visible_ratio",
        "ratio",
    }:
        return None
    upper = payload["upper"]
    if not isinstance(upper, dict) or set(upper) != {
        "ai",
        "dock",
        "media",
    }:
        return None
    ai = upper["ai"]
    if not isinstance(ai, dict) or set(ai) != {
        "last_visible_ratio",
        "manual_collapsed",
        "ratio",
    }:
        return None
    dock = upper["dock"]
    if not isinstance(dock, dict) or set(dock) != {
        "last_visible_ratio",
        "manual_collapsed",
        "ratio",
    }:
        return None
    media = upper["media"]
    if not isinstance(media, dict) or set(media) != {"ratio"}:
        return None

    root_ratio = _optional_ratio(root["ratio"])
    root_last_visible_ratio = _optional_ratio(root["last_visible_ratio"])
    ai_ratio = _optional_ratio(ai["ratio"])
    ai_last_visible_ratio = _optional_ratio(ai["last_visible_ratio"])
    dock_ratio = _optional_ratio(dock["ratio"])
    dock_last_visible_ratio = _optional_ratio(dock["last_visible_ratio"])
    media_ratio = _optional_ratio(media["ratio"])
    manual_collapsed = dock["manual_collapsed"]
    ai_manual_collapsed = ai["manual_collapsed"]
    if (
        root_ratio is None
        or root_last_visible_ratio is None
        or ai_ratio is None
        or ai_last_visible_ratio is None
        or dock_ratio is None
        or dock_last_visible_ratio is None
        or media_ratio is None
        or not isinstance(manual_collapsed, bool)
        or not isinstance(ai_manual_collapsed, bool)
    ):
        return None
    return _WorkspaceLayoutPreferenceRecord(
        version=version,
        root_ratio=root_ratio,
        root_last_visible_ratio=root_last_visible_ratio,
        dock_ratio=dock_ratio,
        dock_manual_collapsed=manual_collapsed,
        dock_last_visible_ratio=dock_last_visible_ratio,
        ai_ratio=ai_ratio,
        ai_manual_collapsed=ai_manual_collapsed,
        ai_last_visible_ratio=ai_last_visible_ratio,
        media_ratio=media_ratio,
        task_layout=task_layout,
    )


def _decode_v2_payload(
    payload: dict[object, object],
) -> _WorkspaceLayoutPreferenceRecord | None:
    """Decode the exact v2 record and upgrade it in memory."""

    root = payload["root"]
    if not isinstance(root, dict) or set(root) != {
        "last_visible_ratio",
        "ratio",
    }:
        return None
    upper = payload["upper"]
    if not isinstance(upper, dict) or set(upper) != {"ai", "dock"}:
        return None
    ai = upper["ai"]
    if not isinstance(ai, dict) or set(ai) != {
        "last_visible_ratio",
        "manual_collapsed",
        "ratio",
    }:
        return None
    dock = upper["dock"]
    if not isinstance(dock, dict) or set(dock) != {
        "last_visible_ratio",
        "manual_collapsed",
        "ratio",
    }:
        return None

    root_ratio = _optional_ratio(root["ratio"])
    root_last_visible_ratio = _optional_ratio(root["last_visible_ratio"])
    ai_ratio = _optional_ratio(ai["ratio"])
    ai_last_visible_ratio = _optional_ratio(ai["last_visible_ratio"])
    dock_ratio = _optional_ratio(dock["ratio"])
    dock_last_visible_ratio = _optional_ratio(dock["last_visible_ratio"])
    dock_manual_collapsed = dock["manual_collapsed"]
    ai_manual_collapsed = ai["manual_collapsed"]
    if (
        root_ratio is None
        or root_last_visible_ratio is None
        or ai_ratio is None
        or ai_last_visible_ratio is None
        or dock_ratio is None
        or dock_last_visible_ratio is None
        or not isinstance(dock_manual_collapsed, bool)
        or not isinstance(ai_manual_collapsed, bool)
    ):
        return None
    return _WorkspaceLayoutPreferenceRecord(
        version=_SCHEMA_VERSION,
        task_layout=_DEFAULT_TASK_LAYOUT,
        root_ratio=root_ratio,
        root_last_visible_ratio=root_last_visible_ratio,
        dock_ratio=dock_ratio,
        dock_manual_collapsed=dock_manual_collapsed,
        dock_last_visible_ratio=dock_last_visible_ratio,
        ai_ratio=ai_ratio,
        ai_manual_collapsed=ai_manual_collapsed,
        ai_last_visible_ratio=ai_last_visible_ratio,
        media_ratio=_DEFAULT_MEDIA_RATIO,
    )


def _optional_ratio(value: object) -> float | None:
    """Return a finite normalized ratio or None."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or not 0.0 < number < 1.0:
        return None
    normalized = round(number, 6)
    if not 0.0 < normalized < 1.0:
        return None
    return normalized


def _require_ratio(value: object) -> float:
    ratio = _optional_ratio(value)
    if ratio is None:
        raise ValueError("workspace layout ratio must be finite and normalized")
    return ratio


def _task_layout_is_valid(value: object) -> bool:
    """One built-in layout identity; the owner maps unknown ids to default."""

    if not isinstance(value, str):
        return False
    if not value or len(value) > _TASK_LAYOUT_MAX_LENGTH:
        return False
    return all(character.isalnum() or character in "-_" for character in value)


def _require_task_layout(value: object) -> str:
    if not _task_layout_is_valid(value):
        raise ValueError("workspace task layout identity is not valid")
    return str(value)


def _require_bool(value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError("workspace layout collapse state must be boolean")
    return value


class _WorkspaceLayoutPreferences:
    """Single application-level QSettings adapter for workspace layout."""

    def __init__(self, *, _settings: _SettingsLike | None = None) -> None:
        if _settings is None:
            _settings = QSettings(
                QSettings.Format.IniFormat,
                QSettings.Scope.UserScope,
                _ORGANIZATION_NAME,
                _APPLICATION_NAME,
            )
        self._settings: _SettingsLike = _settings

    def read(self) -> _WorkspaceLayoutPreferenceRecord | None:
        try:
            self._settings.sync()
            if not self._settings_status_is_ok():
                return None
            return _WorkspaceLayoutPreferencesCodec.decode(
                self._settings.value(_SETTINGS_KEY, None)
            )
        except Exception:
            return None

    def write(self, record: _WorkspaceLayoutPreferenceRecord) -> bool:
        try:
            serialized = _WorkspaceLayoutPreferencesCodec.encode(record)
        except (TypeError, ValueError):
            return False

        previous = _MISSING
        try:
            previous = self._settings.value(_SETTINGS_KEY, None)
            self._settings.setValue(_SETTINGS_KEY, serialized)
            self._settings.sync()
            if not self._settings_status_is_ok():
                raise OSError(
                    "workspace layout preferences could not be synced"
                )
            return True
        except Exception:
            self._restore(previous)
            return False

    def _settings_status_is_ok(self) -> bool:
        return self._settings.status() == QSettings.Status.NoError

    def _restore(self, previous: object) -> None:
        try:
            if previous is _MISSING or previous is None:
                self._settings.remove(_SETTINGS_KEY)
            else:
                self._settings.setValue(_SETTINGS_KEY, previous)
            self._settings.sync()
        except Exception:
            pass


class _NullWorkspaceLayoutPreferences:
    """Safe default for direct non-application window construction."""

    def read(self) -> None:
        return None

    def write(self, _record: _WorkspaceLayoutPreferenceRecord) -> bool:
        return False


_NULL_PREFERENCES = _NullWorkspaceLayoutPreferences()
_PREFERENCES_BY_APPLICATION: weakref.WeakKeyDictionary[
    QCoreApplication,
    _WorkspaceLayoutPreferences | _NullWorkspaceLayoutPreferences,
] = weakref.WeakKeyDictionary()


def _bind_workspace_layout_preferences(
    application: QCoreApplication,
    preferences: _WorkspaceLayoutPreferences | _NullWorkspaceLayoutPreferences,
) -> None:
    _PREFERENCES_BY_APPLICATION[application] = preferences


def _unbind_workspace_layout_preferences(
    application: QCoreApplication,
    preferences: _WorkspaceLayoutPreferences | _NullWorkspaceLayoutPreferences,
) -> None:
    try:
        if _PREFERENCES_BY_APPLICATION.get(application) is preferences:
            del _PREFERENCES_BY_APPLICATION[application]
    except (KeyError, TypeError):
        pass


def _workspace_layout_preferences_for_current_application() -> (
    _WorkspaceLayoutPreferences | _NullWorkspaceLayoutPreferences
):
    application = QCoreApplication.instance()
    if application is None:
        return _NULL_PREFERENCES
    try:
        return _PREFERENCES_BY_APPLICATION.get(application, _NULL_PREFERENCES)
    except TypeError:
        return _NULL_PREFERENCES


__all__ = []
