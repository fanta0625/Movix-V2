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
        version=4,
        root_ratio=0.52,
        root_last_visible_ratio=0.53,
        dock_ratio=0.31,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.32,
        ai_ratio=0.2,
        ai_manual_collapsed=True,
        ai_last_visible_ratio=0.21,
        media_ratio=0.26,
        task_layout=task_layout,
    )


def _v3_payload() -> str:
    return json.dumps(
        {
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
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def test_current_record_round_trips_the_task_layout() -> None:
    record = _record("color")
    decoded = _WorkspaceLayoutPreferencesCodec.decode(
        _WorkspaceLayoutPreferencesCodec.encode(record)
    )
    assert decoded == record


def test_v3_record_migrates_to_the_default_task_layout() -> None:
    decoded = _WorkspaceLayoutPreferencesCodec.decode(_v3_payload())
    assert decoded is not None
    # The in-memory migration keeps the source version and is upgraded when
    # the owner next writes the current shape.
    assert decoded.version == 3
    assert decoded.task_layout == "edit"
    assert decoded.media_ratio == pytest.approx(0.26)


def test_v3_in_memory_record_is_upgraded_when_written() -> None:
    v3 = _WorkspaceLayoutPreferenceRecord(
        version=3,
        root_ratio=0.52,
        root_last_visible_ratio=0.53,
        dock_ratio=0.31,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.32,
        ai_ratio=0.2,
        ai_manual_collapsed=True,
        ai_last_visible_ratio=0.21,
        media_ratio=0.26,
    )
    decoded = _WorkspaceLayoutPreferencesCodec.decode(
        _WorkspaceLayoutPreferencesCodec.encode(v3)
    )
    assert decoded is not None
    assert decoded.version == 4
    assert decoded.task_layout == "edit"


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
                ai_ratio=record.ai_ratio,
                ai_manual_collapsed=record.ai_manual_collapsed,
                ai_last_visible_ratio=record.ai_last_visible_ratio,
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
