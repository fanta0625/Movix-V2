"""Application-private layout preference codec, including task layouts."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("PySide6")

from movix.ui.qt._workspace_layout_preferences import (
    _WorkspaceLayoutPreferenceRecord,
    _WorkspaceLayoutPreferences,
    _WorkspaceLayoutPreferencesCodec,
)


class _FakeSettings:
    def __init__(self) -> None:
        from PySide6.QtCore import QSettings

        self.values: dict[str, object] = {}
        self.fail_writes = False
        self._ok = QSettings.Status.NoError
        self._error = QSettings.Status.AccessError

    def value(self, key: str, default: object) -> object:
        return self.values.get(key, default)

    def setValue(self, key: str, value: object) -> None:
        if self.fail_writes:
            raise OSError("settings are read-only")
        self.values[key] = value

    def remove(self, key: str) -> None:
        self.values.pop(key, None)

    def sync(self) -> None:
        return None

    def status(self):
        return self._error if self.fail_writes else self._ok


def _record(task_layout: str = "edit") -> _WorkspaceLayoutPreferenceRecord:
    return _WorkspaceLayoutPreferenceRecord(
        version=5,
        root_ratio=0.52,
        root_last_visible_ratio=0.53,
        dock_ratio=0.31,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.32,
        media_ratio=0.26,
        task_layout=task_layout,
    )


def _legacy_payload(version: int) -> str:
    """Return one retired record shape this build must never migrate."""

    if version == 2:
        payload: dict[str, object] = {
            "root": {"last_visible_ratio": 0.53, "ratio": 0.52},
            "upper": {
                "ai": {"ratio": 0.2},
                "dock": {
                    "last_visible_ratio": 0.32,
                    "manual_collapsed": False,
                    "ratio": 0.31,
                },
            },
            "version": 2,
        }
    elif version == 3:
        payload = {
            "root": {"last_visible_ratio": 0.53, "ratio": 0.52},
            "upper": {
                "ai": {
                    "last_visible_ratio": 0.21,
                    "manual_collapsed": True,
                    "ratio": 0.2,
                },
                "dock": {
                    "last_visible_ratio": 0.32,
                    "manual_collapsed": False,
                    "ratio": 0.31,
                },
                "media": {"ratio": 0.26},
            },
            "version": 3,
        }
    else:
        # v4 already carried the Media ratio and the task layout identity, so
        # only the version distinguishes it from the current record.
        payload = json.loads(
            _WorkspaceLayoutPreferencesCodec.encode(_record("color"))
        )
        payload["version"] = version
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def test_current_record_round_trips_the_task_layout() -> None:
    record = _record("color")
    encoded = _WorkspaceLayoutPreferencesCodec.encode(record)
    assert json.loads(encoded)["version"] == 5
    decoded = _WorkspaceLayoutPreferencesCodec.decode(encoded)
    assert decoded == record


@pytest.mark.parametrize("version", [1, 2, 3, 4, 6, 99])
def test_only_the_current_version_is_a_reader_input(version: int) -> None:
    """Retired, unknown and future records safe-fail to the default layout."""

    payload = _legacy_payload(version) if version in (2, 3, 4) else json.dumps(
        {"version": version}
    )
    assert _WorkspaceLayoutPreferencesCodec.decode(payload) is None


def test_retired_records_are_never_rewritten_by_a_read() -> None:
    settings = _FakeSettings()
    preferences = _WorkspaceLayoutPreferences(_settings=settings)
    for version in (2, 3, 4):
        stored = _legacy_payload(version)
        settings.values["workspace/layout_preferences"] = stored
        assert preferences.read() is None
        # Reading never migrates, rewrites or clears the stored value.
        assert settings.values["workspace/layout_preferences"] == stored


def test_non_current_in_memory_record_is_never_written() -> None:
    retired = _WorkspaceLayoutPreferenceRecord(
        version=4,
        root_ratio=0.52,
        root_last_visible_ratio=0.53,
        dock_ratio=0.31,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.32,
        media_ratio=0.26,
    )
    with pytest.raises(ValueError):
        _WorkspaceLayoutPreferencesCodec.encode(retired)


@pytest.mark.parametrize("value", ["", "contains space", "x" * 33, 7])
def test_invalid_task_layout_is_never_encoded(value: object) -> None:
    record = _record("edit")
    with pytest.raises(ValueError):
        _WorkspaceLayoutPreferencesCodec.encode(
            _WorkspaceLayoutPreferenceRecord(
                version=record.version,
                root_ratio=record.root_ratio,
                root_last_visible_ratio=record.root_last_visible_ratio,
                dock_ratio=record.dock_ratio,
                dock_manual_collapsed=record.dock_manual_collapsed,
                dock_last_visible_ratio=record.dock_last_visible_ratio,
                media_ratio=record.media_ratio,
                task_layout=value,  # type: ignore[arg-type]
            )
        )


def test_corrupt_task_layout_falls_back_to_no_preference() -> None:
    payload = json.loads(_WorkspaceLayoutPreferencesCodec.encode(_record("audio")))
    payload["task_layout"] = "not a layout id"
    assert _WorkspaceLayoutPreferencesCodec.decode(
        json.dumps(payload)
    ) is None


def test_write_failure_restores_the_previous_record() -> None:
    settings = _FakeSettings()
    preferences = _WorkspaceLayoutPreferences(_settings=settings)
    assert preferences.write(_record("audio"))
    previous = settings.values["workspace/layout_preferences"]
    settings.fail_writes = True
    assert preferences.write(_record("color")) is False
    settings.fail_writes = False
    assert settings.values["workspace/layout_preferences"] == previous
    decoded = preferences.read()
    assert decoded is not None and decoded.task_layout == "audio"
