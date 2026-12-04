"""Recent-project list: private preference owner and real Welcome surface."""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    return application


def _wait_until(predicate, *, timeout_ms: int = 2000) -> bool:
    from PySide6.QtCore import QElapsedTimer
    from PySide6.QtTest import QTest

    timer = QElapsedTimer()
    timer.start()
    while timer.elapsed() < timeout_ms:
        _app().processEvents()
        if predicate():
            return True
        QTest.qWait(5)
    return predicate()


class _FakeSettings:
    """In-memory settings surface with an injectable write failure."""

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


@pytest.fixture
def bound_recent_projects():
    """Bind one in-memory owner for the current application."""

    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt._recent_projects import (
        _RecentProjectsOwner,
        _bind_recent_projects,
        _unbind_recent_projects,
    )

    application = QCoreApplication.instance()
    assert application is not None
    owner = _RecentProjectsOwner(_settings=_FakeSettings())
    _bind_recent_projects(application, owner)
    try:
        yield owner
    finally:
        _unbind_recent_projects(application, owner)


@pytest.fixture(autouse=True)
def _accept_default_new_project(monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt import product_shell
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    class _AcceptedNewProjectDialog(_NewProjectDialog):
        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        product_shell,
        "_NewProjectDialog",
        _AcceptedNewProjectDialog,
    )


def _entry(entries):
    from movix.ui.qt._recent_projects import _RecentProjectEntry

    return _RecentProjectEntry(*entries)


def test_owner_orders_deduplicates_and_bounds_the_list(tmp_path: Path) -> None:
    from movix.ui.qt._recent_projects import (
        MAX_RECENT_PROJECTS,
        record_entry,
    )

    start = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
    entries = ()
    for index in range(MAX_RECENT_PROJECTS + 3):
        entries = record_entry(
            entries,
            tmp_path / f"project-{index}.movix",
            now=start + timedelta(minutes=index),
        )
    assert len(entries) == MAX_RECENT_PROJECTS
    assert entries[0].name == f"project-{MAX_RECENT_PROJECTS + 2}"
    assert entries[-1].name == "project-3"
    # Re-recording an existing path moves it to the front without duplicating.
    entries = record_entry(
        entries,
        tmp_path / "project-5.movix",
        now=start + timedelta(hours=1),
    )
    assert len(entries) == MAX_RECENT_PROJECTS
    assert entries[0].name == "project-5"
    assert [item.path for item in entries].count(entries[0].path) == 1


def test_owner_removal_and_empty_name_fallback(tmp_path: Path) -> None:
    from movix.ui.qt._recent_projects import record_entry, remove_entry

    entries = record_entry((), tmp_path / "first.movix")
    entries = record_entry(entries, tmp_path / "second.movix")
    entries = remove_entry(entries, tmp_path / "second.movix")
    assert [item.name for item in entries] == ["first"]
    assert remove_entry(entries, tmp_path / "absent.movix") == entries

    odd = tmp_path / ".movix"
    odd.write_bytes(b"{}")
    recorded = record_entry((), odd)
    assert recorded[0].name
    assert recorded[0].name.strip()


def test_owner_codec_round_trip_and_strict_rejection(tmp_path: Path) -> None:
    from movix.ui.qt._recent_projects import (
        decode_entries,
        encode_entries,
        record_entry,
    )

    entries = record_entry((), tmp_path / "alpha.movix")
    serialized = encode_entries(entries)
    payload = json.loads(serialized)
    assert payload["version"] == 1
    assert decode_entries(serialized) == entries

    assert decode_entries(None) is None
    assert decode_entries("not json") is None
    assert decode_entries(json.dumps({"version": 1})) is None
    assert decode_entries(
        json.dumps({"version": 2, "projects": []})
    ) is None
    assert decode_entries(
        json.dumps(
            {
                "version": 1,
                "projects": [
                    {"last_opened": "2026-11-01T12:00:00+00:00", "name": "a"}
                ],
            }
        )
    ) is None
    assert decode_entries(
        json.dumps(
            {
                "version": 1,
                "projects": [
                    {
                        "last_opened": "2026-11-01T12:00:00",
                        "name": "a",
                        "path": "C:/a.movix",
                    }
                ],
            }
        )
    ) is None


def test_owner_state_distinguishes_available_and_missing(tmp_path: Path) -> None:
    from movix.ui.qt._recent_projects import (
        _RecentProjectEntryState,
        _entry_state,
        record_entry,
    )

    present = tmp_path / "present.movix"
    present.write_bytes(b"{}")
    available = record_entry((), present)[0]
    absent = record_entry((), tmp_path / "absent.movix")[0]
    assert _entry_state(available) == _RecentProjectEntryState.AVAILABLE
    assert _entry_state(absent) == _RecentProjectEntryState.MISSING


def test_owner_write_failure_keeps_the_session_projection(tmp_path: Path) -> None:
    from movix.ui.qt._recent_projects import _RecentProjectsOwner

    settings = _FakeSettings()
    settings.fail_writes = True
    owner = _RecentProjectsOwner(_settings=settings)
    entries = owner.record(tmp_path / "unwritten.movix")
    assert [item.name for item in entries] == ["unwritten"]
    assert owner.entries() == entries
    settings.fail_writes = False
    assert _RecentProjectsOwner(_settings=settings).entries() == ()


def _window():
    from movix.ui.qt.product_shell import WorkspaceWindow

    return WorkspaceWindow()


def _dispose(window) -> None:
    window.hide()
    window.deleteLater()
    _app().processEvents()


def _make_project(window, path: Path) -> None:
    result = window.new_project(path.resolve())
    assert result is not None
    assert result.status.value == "committed"


def _close_to_welcome(window) -> None:
    while window.workspace.observe().tabs:
        assert window.close_current()
        window._sync_from_workspace()
    assert window.workspace.observe().tabs == ()
    assert window._page_host.currentWidget() is window._welcome_page


def test_new_and_open_record_recent_projects_without_touching_the_project(
    tmp_path: Path,
    bound_recent_projects,
) -> None:
    window = _window()
    first = (tmp_path / "first-project.movix").resolve()
    second = (tmp_path / "second-project.movix").resolve()

    _make_project(window, first)
    _make_project(window, second)
    tab = window.workspace.observe().tabs[1]
    assert tab.display_name == "second-project"
    assert tab.is_dirty is False
    _close_to_welcome(window)

    entries = bound_recent_projects.entries()
    assert [item.name for item in entries] == ["second-project", "first-project"]
    assert [Path(item.path) for item in entries] == [second, first]

    section = window._welcome_page.recent_section
    assert not section.isHidden()
    names = [
        card.name._full_text for card in section._cards.values()
    ]
    assert "second-project" in names
    assert len(section._cards) == 2
    assert section.summary.text().startswith("Recent projects (2)")

    # The list is application preference state, never Project truth.
    assert window.workspace.observe().tabs == ()
    assert second.is_file()
    _dispose(window)


def test_welcome_recent_list_opens_through_the_single_open_lifecycle(
    tmp_path: Path,
    bound_recent_projects,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    window = _window()
    window.show()
    target = (tmp_path / "reopen-me.movix").resolve()
    _make_project(window, target)
    _close_to_welcome(window)

    section = window._welcome_page.recent_section
    assert len(section._cards) == 1
    card = next(iter(section._cards.values()))
    # A tile opens on a real double-click, the same gesture a Media card uses.
    QTest.mouseClick(card, Qt.MouseButton.LeftButton)
    QTest.mouseDClick(card, Qt.MouseButton.LeftButton)
    assert _wait_until(lambda: window.workspace.observe().tabs != ())
    state = window.workspace.observe()
    assert len(state.tabs) == 1
    assert Path(state.tabs[0].path) == target
    assert state.tabs[0].is_dirty is False
    assert window._welcome_page.feedback.text() == ""
    _dispose(window)


def test_welcome_recent_missing_project_is_explained_and_removable(
    tmp_path: Path,
    bound_recent_projects,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _window()
    window.show()
    target = (tmp_path / "gone.movix").resolve()
    _make_project(window, target)
    _close_to_welcome(window)
    target.unlink()

    section = window._welcome_page.recent_section
    assert len(section._cards) == 1
    card = next(iter(section._cards.values()))
    assert "(missing)" not in card.detail._full_text
    QTest.mouseClick(card, Qt.MouseButton.LeftButton)
    QTest.mouseDClick(card, Qt.MouseButton.LeftButton)
    assert _wait_until(
        lambda: str(target) in window._welcome_page.feedback.text()
    )
    assert window.workspace.observe().tabs == ()
    card = next(iter(section._cards.values()))
    assert "(missing)" in card.detail._full_text
    QTest.mouseClick(card, Qt.MouseButton.LeftButton)
    _app().processEvents()
    assert section.remove_button.isEnabled()

    QTest.mouseClick(section.remove_button, Qt.MouseButton.LeftButton)
    _app().processEvents()
    assert len(section._cards) == 0
    assert section.isHidden()
    assert bound_recent_projects.entries() == ()
    assert window.workspace.observe().tabs == ()
    _dispose(window)


def test_recent_open_failure_is_structured_feedback_without_phantom_tab(
    tmp_path: Path,
    bound_recent_projects,
) -> None:
    window = _window()
    missing = (tmp_path / "vanished.movix").resolve()

    window._open_recent_project_path(str(missing))

    state = window.workspace.observe()
    assert state.tabs == ()
    assert window._page_host.currentWidget() is window._welcome_page
    assert str(missing) in window._welcome_page.feedback.text()
    assert bound_recent_projects.entries() == ()
    _dispose(window)


def test_status_bar_shows_the_exact_current_project_path(
    tmp_path: Path,
    bound_recent_projects,
) -> None:
    from PySide6.QtWidgets import QLabel

    window = _window()
    window.resize(1_600, 900)
    window.show()
    _app().processEvents()
    label = window.findChild(QLabel, "movix-project-path-status")
    assert label is not None
    assert label.isHidden()

    target = (tmp_path / "path-status.movix").resolve()
    _make_project(window, target)
    assert label.path_text == str(target)
    assert label.toolTip() == str(target)
    assert not label.isHidden()
    shown = label.text()
    assert shown
    if shown != str(target):
        # A narrow window elides from the left but never hides the file name.
        assert shown.startswith("…")
        assert shown.endswith(target.name)

    _close_to_welcome(window)
    assert label.text() == ""
    assert label.isHidden()
    _dispose(window)
