"""Real Workspace acceptance for the Project recovery product loop."""

from __future__ import annotations

import shutil
import threading
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    ProjectRecoveryOwner,
    RecoveryCandidateState,
    RecoveryProtectionState,
    RestoreRecoveredProjectRequest,
    SaveWorkspaceProjectAsRequest,
    SaveWorkspaceProjectRequest,
    Workspace,
)
from movix.app.project_storage import _StandardLibraryPreparedProjectStorage
from movix.core import (
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
)
from movix.editing import ProjectEditRequest, ReplaceProgramSettingsEdit
from tests.ui.support.semantic import WorkspaceDriver


class _Clock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.value = start

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class _DelayedStorage:
    """Real publication port that can hold the recovery writer inside a job."""

    def __init__(self) -> None:
        self._inner = _StandardLibraryPreparedProjectStorage()
        self.gate = threading.Event()
        self.entered = threading.Event()

    def prepare_publication(self, request: object) -> object:
        self.entered.set()
        assert self.gate.wait(30.0), "the test never released the writer"
        return self._inner.prepare_publication(request)  # type: ignore[arg-type]

    def publish_prepared(self, plan: object) -> object:
        return self._inner.publish_prepared(plan)  # type: ignore[arg-type]

    def discard_prepared(self, plan: object) -> None:
        self._inner.discard_prepared(plan)  # type: ignore[arg-type]


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(25, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _advance(recovery: ProjectRecoveryOwner, clock: _Clock, seconds: float) -> None:
    clock.advance(seconds)
    recovery.tick()
    assert recovery.flush(10.0)
    recovery.tick()


def _ordinary_edit(session: object, name: str) -> None:
    """Apply one real, ordinary persistent mutation through the session."""
    observation = session.observe()
    current = observation.project.sequence.program_settings
    changed = ProgramSettings(
        current.edit_rate,
        ProgramCanvas(
            current.canvas.width_pixels + 2,
            current.canvas.height_pixels,
            current.canvas.pixel_aspect_ratio,
        ),
    )
    result = session.editing.execute(
        ProjectEditRequest(
            observation.editing.version,
            (ReplaceProgramSettingsEdit(changed),),
            name,
        )
    )
    assert result.status.value == "committed"


class _Harness:
    def __init__(self, application: object, tmp_path: Path) -> None:
        from movix.ui.qt import WorkspaceWindow

        self.application = application
        self.tmp_path = tmp_path
        self.clock = _Clock()
        self.recovery = self._new_owner()
        self.window = WorkspaceWindow(Workspace(_project_recovery=self.recovery))
        self.window.resize(1_200, 820)
        self.window.show()
        self.pump()

    def _new_owner(self) -> ProjectRecoveryOwner:
        return ProjectRecoveryOwner(
            root=self.tmp_path / "recovery-store",
            _monotonic=self.clock,
            _wall_clock=lambda: 1_700_000_000.0 + (self.clock.value - 1_000.0),
        )

    def pump(self, rounds: int = 6) -> None:
        for _ in range(rounds):
            self.application.processEvents()

    def sync(self) -> None:
        """Project the current Workspace state, as a command result would."""
        self.window._sync_from_workspace()
        self.pump(4)

    def driver(self) -> WorkspaceDriver:
        return WorkspaceDriver(self.window, application=self.application)

    def new_project(self, name: str) -> object:
        result = self.window.workspace.new_project(
            NewWorkspaceProjectRequest(
                project_name=name,
                sequence_name="Sequence",
                timeline_name="Timeline",
                target=self.tmp_path / f"{name}.movix",
                replace_existing=False,
                program_settings=_settings(),
                expected_workspace_revision=(
                    self.window.workspace.observe().workspace_revision
                ),
            )
        )
        assert result.status.value == "committed"
        self.window._sync_from_workspace()
        self.pump(4)
        return self.window.workspace.observe().tabs[-1]

    def session_for(self, tab: object) -> object:
        return self.window.workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )

    def open_project(self, path: Path) -> object:
        result = self.window.workspace.open_project(
            OpenWorkspaceProjectRequest(
                path=path,
                expected_workspace_revision=(
                    self.window.workspace.observe().workspace_revision
                ),
            )
        )
        assert result.status.value == "committed", result
        self.window._sync_from_workspace()
        self.pump(4)
        return next(
            tab
            for tab in self.window.workspace.observe().tabs
            if tab.tab_id == result.workspace_state.current_tab_id
        )

    def save(self, tab: object) -> object:
        current = next(
            item
            for item in self.window.workspace.observe().tabs
            if item.tab_id == tab.tab_id
        )
        result = self.window.workspace.save_project(
            SaveWorkspaceProjectRequest(
                tab_id=current.tab_id,
                session_id=current.session_id,
                expected_tab_revision=current.tab_revision,
                expected_session_revision=current.session_revision,
                expected_project_revision=current.project_revision,
            )
        )
        self.window._sync_from_workspace()
        self.pump(4)
        return result

    def save_as(self, tab: object, target: Path) -> object:
        """Save one tab to a new path through the real Workspace entry."""
        current = next(
            item
            for item in self.window.workspace.observe().tabs
            if item.tab_id == tab.tab_id
        )
        result = self.window.workspace.save_project_as(
            SaveWorkspaceProjectAsRequest(
                current.tab_id,
                current.session_id,
                target,
                False,
                current.tab_revision,
                current.session_revision,
                current.project_revision,
            )
        )
        self.window._sync_from_workspace()
        self.pump(4)
        return result

    def restore_candidate(self, candidate_id: str) -> object:
        """Open one candidate as a recovered branch through the real path."""
        content = self.recovery.load_candidate(candidate_id)
        result = self.window.workspace.restore_recovered_project(
            RestoreRecoveredProjectRequest(
                candidate_id=candidate_id,
                project=content.project,
                source_path=content.candidate.source_path,
                source_schema=content.candidate.source_schema,
                display_name=content.candidate.display_name,
                snapshot_time=content.candidate.snapshot_time,
                expected_workspace_revision=(
                    self.window.workspace.observe().workspace_revision
                ),
            )
        )
        assert result.status.value == "committed", result
        self.window._sync_from_workspace()
        self.pump(4)
        return next(
            tab
            for tab in self.window.workspace.observe().tabs
            if tab.tab_id == result.workspace_state.current_tab_id
        )

    def restart(self) -> None:
        """Replace the window and owner while keeping the recovery directory."""
        self.window._close_project_recovery()
        self.window.hide()
        self.window.deleteLater()
        self.pump(6)
        self.recovery = self._new_owner()
        from movix.ui.qt import WorkspaceWindow

        self.window = WorkspaceWindow(Workspace(_project_recovery=self.recovery))
        self.window.resize(1_200, 820)
        self.window.show()
        self.pump()

    def close(self) -> None:
        self.window._close_project_recovery()
        self.window.hide()
        self.pump(4)


@pytest.fixture()
def harness(qt_application: object, tmp_path: Path):
    pytest.importorskip("PySide6")
    instance = _Harness(qt_application, tmp_path)
    yield instance
    instance.close()


def test_crash_restart_offers_the_candidate_and_recovers_it_as_a_dirty_tab(
    harness: _Harness,
) -> None:
    tab = harness.new_project("Recovered Work")
    session = harness.session_for(tab)
    source_file = harness.tmp_path / "Recovered Work.movix"
    original_bytes = source_file.read_bytes()

    _ordinary_edit(session, "Adjust program settings")
    harness.sync()
    driver = harness.driver()
    assert "waiting for the first copy" in driver.recovery_protection_text()

    _advance(harness.recovery, harness.clock, 120.0)
    driver.process_events()
    driver.wait_for(
        lambda: "saved copy" in driver.recovery_protection_text(),
        description="protection projection to report a saved copy",
        observe=driver.recovery_protection_text,
    )
    candidate = harness.recovery.observe().candidates[0]
    assert candidate.state is RecoveryCandidateState.USABLE
    assert candidate.display_name == "Recovered Work"

    # The next start has no tab: the candidate is offered on the Welcome page
    # as its own section, and nothing is auto-opened or auto-selected.
    harness.restart()
    driver = harness.driver()
    driver.wait_for(
        lambda: bool(driver.welcome_recovery_entries()),
        description="Welcome recovery entry",
        observe=driver.welcome_recovery_entries,
    )
    entries = driver.welcome_recovery_entries()
    assert len(entries) == 1
    assert "Recovered Work" in entries[0]
    assert harness.window.workspace.observe().tabs == ()

    # Recovery is always an explicit, confirmed action: the user opens the
    # review surface from the Welcome section and chooses the candidate.
    driver.open_recovery_dialog()
    assert driver.recovery_candidate_rows()
    driver.select_recovery_candidate(0)
    driver.click_recovery_action("recover")

    def recovered_tab() -> object | None:
        tabs = [
            item
            for item in harness.window.workspace.observe().tabs
            if item.source_kind.value == "recovered"
        ]
        return tabs[0] if tabs else None

    driver.wait_for(
        lambda: recovered_tab() is not None,
        description="recovered tab to open",
        observe=recovered_tab,
    )
    recovered = recovered_tab()
    assert recovered is not None
    assert recovered.is_dirty
    assert recovered.is_current
    assert recovered.display_name == "Recovered Work"
    # The original Project file is unchanged and the history starts empty.
    assert source_file.read_bytes() == original_bytes
    recovered_session = harness.session_for(recovered)
    observation = recovered_session.observe()
    assert observation.state.is_dirty
    history = observation.editing.history
    assert history.entry_count == 0
    assert history.cursor == 0
    assert not history.can_undo
    assert any(
        item.recovered_at is not None
        for item in harness.recovery.observe().candidates
    )


def test_recovery_dialog_reviews_and_recovers_a_selected_candidate(
    harness: _Harness,
) -> None:
    tab = harness.new_project("Dialog Flow")
    session = harness.session_for(tab)
    _ordinary_edit(session, "Edit")
    _advance(harness.recovery, harness.clock, 120.0)

    driver = harness.driver()
    driver.open_recovery_dialog_from_menu()
    rows = driver.recovery_candidate_rows()
    assert len(rows) == 1
    assert rows[0][0] == "Dialog Flow.movix"
    assert "Recoverable" in rows[0][2]

    driver.select_recovery_candidate(0)
    details = driver.recovery_details_text()
    assert "Dialog Flow" in details
    assert "Source:" in details
    driver.click_recovery_action("recover")

    driver.wait_for(
        lambda: len(harness.window.workspace.observe().tabs) == 2,
        description="recovered tab to open",
        observe=lambda: len(harness.window.workspace.observe().tabs),
    )
    tabs = harness.window.workspace.observe().tabs
    assert {item.source_kind.value for item in tabs} == {
        "canonical",
        "recovered",
    }


def test_recovered_tab_is_protected_by_save_as_and_never_overwrites_the_source(
    harness: _Harness,
) -> None:
    tab = harness.new_project("Save As Flow")
    session = harness.session_for(tab)
    source_file = harness.tmp_path / "Save As Flow.movix"
    original_bytes = source_file.read_bytes()
    _ordinary_edit(session, "Edit")
    _advance(harness.recovery, harness.clock, 120.0)
    candidate = harness.recovery.observe().candidates[0]

    content = harness.recovery.load_candidate(candidate.candidate_id)
    restored = harness.window.workspace.restore_recovered_project(
        RestoreRecoveredProjectRequest(
            candidate_id=candidate.candidate_id,
            project=content.project,
            source_path=content.candidate.source_path,
            source_schema=content.candidate.source_schema,
            display_name=content.candidate.display_name,
            snapshot_time=content.candidate.snapshot_time,
            expected_workspace_revision=(
                harness.window.workspace.observe().workspace_revision
            ),
        )
    )
    assert restored.status.value == "committed"
    harness.window._sync_from_workspace()
    harness.pump(4)
    recovered = next(
        item
        for item in harness.window.workspace.observe().tabs
        if item.tab_id == restored.workspace_state.current_tab_id
    )

    rejected = harness.window.workspace.save_project(
        SaveWorkspaceProjectRequest(
            tab_id=recovered.tab_id,
            session_id=recovered.session_id,
            expected_tab_revision=recovered.tab_revision,
            expected_session_revision=recovered.session_revision,
            expected_project_revision=recovered.project_revision,
        )
    )
    assert rejected.status.value == "rejected"
    assert rejected.project_session_result is not None
    assert (
        rejected.project_session_result.error.code.value
        == "project_session_save_as_required"
    )
    assert source_file.read_bytes() == original_bytes

    target = harness.tmp_path / "Recovered Copy.movix"
    current = next(
        item
        for item in harness.window.workspace.observe().tabs
        if item.tab_id == recovered.tab_id
    )
    saved = harness.window.workspace.save_project_as(
        SaveWorkspaceProjectAsRequest(
            current.tab_id,
            current.session_id,
            target,
            False,
            current.tab_revision,
            current.session_revision,
            current.project_revision,
        )
    )
    assert saved.status.value == "committed"
    assert target.is_file()
    assert source_file.read_bytes() == original_bytes
    clean = next(
        item
        for item in harness.window.workspace.observe().tabs
        if item.tab_id == recovered.tab_id
    )
    assert not clean.is_dirty
    assert clean.source_kind.value == "canonical"


def test_two_dirty_tabs_are_protected_independently(
    harness: _Harness,
) -> None:
    first_tab = harness.new_project("Alpha")
    first_session = harness.session_for(first_tab)
    second_tab = harness.new_project("Beta")
    second_session = harness.session_for(second_tab)

    _ordinary_edit(first_session, "Alpha edit")
    _ordinary_edit(second_session, "Beta edit")
    _advance(harness.recovery, harness.clock, 120.0)

    state = harness.recovery.observe()
    assert {item.display_name for item in state.candidates} == {
        "Alpha",
        "Beta",
    }
    assert all(
        protection.state is RecoveryProtectionState.PROTECTED
        for protection in state.protections
    )
    assert len({item.tab_id for item in state.protections}) == 2
    assert len({item.session_id for item in state.protections}) == 2

    driver = harness.driver()
    driver.wait_for(
        lambda: "Recovery protection" in driver.recovery_protection_text(),
        description="protection projection to reach the status bar",
        observe=driver.recovery_protection_text,
    )


def test_protection_failure_is_visible_and_retryable(
    harness: _Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tab = harness.new_project("Failing")
    session = harness.session_for(tab)
    _ordinary_edit(session, "Edit")
    monkeypatch.setattr(
        harness.recovery._store,
        "free_space",
        lambda: (1, 10 * 1024**3),
    )

    _advance(harness.recovery, harness.clock, 120.0)
    harness.window._refresh_recovery_projection()
    driver = harness.driver()
    driver.process_events()

    assert "Recovery protection stopped" in driver.recovery_protection_text()
    assert harness.recovery.observe().blocked_issue is not None
    driver.retry_recovery_protection()
    driver.process_events()
    assert harness.recovery.observe().protections


def test_discarding_a_candidate_requires_explicit_confirmation(
    harness: _Harness,
) -> None:
    tab = harness.new_project("Discard")
    session = harness.session_for(tab)
    source_file = harness.tmp_path / "Discard.movix"
    original_bytes = source_file.read_bytes()
    _ordinary_edit(session, "Edit")
    _advance(harness.recovery, harness.clock, 120.0)

    driver = harness.driver()
    driver.open_recovery_dialog_from_menu()
    driver.select_recovery_candidate(0)
    # Cancel first: the safe action must leave every candidate in place.
    driver.discard_selected_recovery_candidate(accept=False)
    assert len(harness.recovery.observe().candidates) == 1
    driver.select_recovery_candidate(0)
    driver.discard_selected_recovery_candidate(accept=True)

    assert harness.recovery.observe().candidates == ()
    assert source_file.read_bytes() == original_bytes


def test_missed_deadline_degrades_and_recovers_through_real_controls(
    harness: _Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The 2-minute promise is reported while the write is still running."""
    storage = _DelayedStorage()
    monkeypatch.setattr(harness.recovery._store, "_storage", storage)
    tab = harness.new_project("Slow Protection")
    session = harness.session_for(tab)
    _ordinary_edit(session, "Edit")
    harness.sync()
    driver = harness.driver()
    assert "waiting for the first copy" in driver.recovery_protection_text()
    assert not driver.recovery_protection_retry_visible()

    harness.clock.advance(120.0)
    harness.recovery.tick()
    assert storage.entered.wait(10.0)

    # One second past the locked boundary, with no usable candidate yet: the
    # tab must report the missed promise and offer the retry action, without
    # waiting for the unrelated 120 s write timeout.
    harness.clock.advance(1.0)
    harness.recovery.tick()
    harness.window._refresh_recovery_projection()
    driver.process_events()
    assert "not updated" in driver.recovery_protection_text()
    assert driver.recovery_protection_retry_visible()
    protection = harness.recovery.observe().protections[0]
    assert protection.state is RecoveryProtectionState.NOT_UPDATED
    assert protection.last_success_time is None

    # Releasing the writer restores the projection: the copy exists and the
    # recovery retry action is withdrawn again.
    storage.gate.set()
    assert harness.recovery.flush(20.0)
    harness.recovery.tick()
    harness.window._refresh_recovery_projection()
    driver.process_events()
    assert "saved copy" in driver.recovery_protection_text()
    assert not driver.recovery_protection_retry_visible()
    driver.wait_for(
        lambda: len(harness.recovery.observe().candidates) == 1,
        description="one usable candidate after the late success",
        observe=lambda: len(harness.recovery.observe().candidates),
    )


def test_two_sources_with_one_core_id_stay_separate_rows(
    harness: _Harness,
) -> None:
    """A copied Project file is a different source, not a second row of one."""
    tab = harness.new_project("Shared Id")
    session = harness.session_for(tab)
    _ordinary_edit(session, "Original edit")
    _advance(harness.recovery, harness.clock, 120.0)
    copy_path = harness.tmp_path / "Shared Id Copy.movix"
    shutil.copy2(harness.tmp_path / "Shared Id.movix", copy_path)
    copied = harness.open_project(copy_path)
    _ordinary_edit(harness.session_for(copied), "Copy edit")
    _advance(harness.recovery, harness.clock, 120.0)

    candidates = harness.recovery.observe().candidates
    assert len(candidates) == 2
    assert {item.project_id for item in candidates} == {candidates[0].project_id}
    assert candidates[0].source != candidates[1].source

    driver = harness.driver()
    driver.open_recovery_dialog_from_menu()
    groups = driver.recovery_group_rows()
    assert len(groups) == 2
    # The duplicated Project name is disambiguated by its source path tail.
    assert "Shared Id.movix" in groups[0] or "Shared Id.movix" in groups[1]
    assert "Shared Id Copy.movix" in groups[0] or "Shared Id Copy.movix" in groups[1]
    assert len(set(groups)) == 2
    rows = driver.recovery_candidate_rows()
    assert {row[0] for row in rows} == {"Shared Id.movix", "Shared Id Copy.movix"}
    original_candidate = next(
        item
        for item in candidates
        if item.source_path.name == "Shared Id.movix"
    )
    copy_candidate = next(
        item
        for item in candidates
        if item.source_path.name == "Shared Id Copy.movix"
    )

    # Deleting one source through the dialog never touches the other source.
    original_index = next(
        index
        for index, row in enumerate(rows)
        if row[0] == "Shared Id.movix"
    )
    driver.select_recovery_candidate(original_index)
    assert driver.recovery_details_text()
    driver.discard_selected_recovery_candidate(accept=True)

    remaining = {
        item.candidate_id for item in harness.recovery.observe().candidates
    }
    assert original_candidate.candidate_id not in remaining
    assert not (
        harness.recovery._store.candidates_root / original_candidate.candidate_id
    ).is_dir()
    assert copy_candidate.candidate_id in remaining
    assert (
        harness.recovery._store.candidates_root / copy_candidate.candidate_id
    ).is_dir()
    # Both Project files themselves are untouched.
    assert (harness.tmp_path / "Shared Id.movix").is_file()
    assert copy_path.is_file()


def test_closing_one_source_with_discard_leaves_other_sources_untouched(
    harness: _Harness,
) -> None:
    """The Discard question is answered through the real close chain."""
    closed_tab = harness.new_project("Close Me")
    kept_tab = harness.new_project("Keep Me")
    _ordinary_edit(harness.session_for(closed_tab), "Closed edit")
    _ordinary_edit(harness.session_for(kept_tab), "Kept edit")
    _advance(harness.recovery, harness.clock, 120.0)
    before = {
        item.display_name: item for item in harness.recovery.observe().candidates
    }
    assert set(before) == {"Close Me", "Keep Me"}

    driver = harness.driver()
    closed_index = next(
        index
        for index, tab in enumerate(harness.window.workspace.observe().tabs)
        if tab.tab_id == closed_tab.tab_id
    )
    driver.close_tab_with_discard(closed_index, recovery="delete")

    assert [tab.display_name for tab in harness.window.workspace.observe().tabs] == [
        "Keep Me"
    ]
    remaining = harness.recovery.observe().candidates
    assert [item.display_name for item in remaining] == ["Keep Me"]
    assert remaining[0].candidate_id == before["Keep Me"].candidate_id
    assert remaining[0].state is RecoveryCandidateState.USABLE
    # The closed source is gone, the untouched source still has its copy.
    assert not (
        harness.recovery._store.candidates_root
        / before["Close Me"].candidate_id
    ).is_dir()
    assert (
        harness.recovery._store.candidates_root
        / before["Keep Me"].candidate_id
    ).is_dir()


def test_retaining_a_discarded_source_marks_only_that_source(
    harness: _Harness,
) -> None:
    closed_tab = harness.new_project("Retain Me")
    kept_tab = harness.new_project("Untouched")
    _ordinary_edit(harness.session_for(closed_tab), "Closed edit")
    _ordinary_edit(harness.session_for(kept_tab), "Kept edit")
    _advance(harness.recovery, harness.clock, 120.0)

    driver = harness.driver()
    closed_index = next(
        index
        for index, tab in enumerate(harness.window.workspace.observe().tabs)
        if tab.tab_id == closed_tab.tab_id
    )
    driver.close_tab_with_discard(closed_index, recovery="retain")

    # The closed tab's protection ended with its terminal close, and the
    # product's own recovery ticker applies the queued life-cycle mark.
    harness.recovery.tick()

    protections = {item.tab_id for item in harness.recovery.observe().protections}
    assert closed_tab.tab_id not in protections
    assert kept_tab.tab_id in protections
    states = {
        item.display_name: item.state
        for item in harness.recovery.observe().candidates
    }
    assert states["Retain Me"] is RecoveryCandidateState.ABANDONED
    assert states["Untouched"] is RecoveryCandidateState.USABLE
    assert len(harness.recovery.observe().groups) == 2


def test_recovered_branch_is_grouped_apart_from_its_original(
    harness: _Harness,
) -> None:
    tab = harness.new_project("Branch Source")
    session = harness.session_for(tab)
    _ordinary_edit(session, "Original edit")
    _advance(harness.recovery, harness.clock, 120.0)
    candidate = harness.recovery.observe().candidates[0]
    content = harness.recovery.load_candidate(candidate.candidate_id)
    restored = harness.window.workspace.restore_recovered_project(
        RestoreRecoveredProjectRequest(
            candidate_id=candidate.candidate_id,
            project=content.project,
            source_path=content.candidate.source_path,
            source_schema=content.candidate.source_schema,
            display_name=content.candidate.display_name,
            snapshot_time=content.candidate.snapshot_time,
            expected_workspace_revision=(
                harness.window.workspace.observe().workspace_revision
            ),
        )
    )
    assert restored.status.value == "committed"
    harness.sync()
    recovered = next(
        item
        for item in harness.window.workspace.observe().tabs
        if item.tab_id == restored.workspace_state.current_tab_id
    )
    _ordinary_edit(harness.session_for(recovered), "Recovered edit")
    _advance(harness.recovery, harness.clock, 120.0)

    state = harness.recovery.observe()
    assert len(state.candidates) == 2
    assert len(state.groups) == 2
    kinds = {
        group.source.origin_kind.value for group in state.groups
    }
    assert kinds == {"canonical", "recovered"}

    driver = harness.driver()
    driver.open_recovery_dialog_from_menu()
    assert len(driver.recovery_group_rows()) == 2


def test_two_recovery_branches_of_one_document_stay_independent(
    harness: _Harness,
) -> None:
    """Two restored branches share id and path but never share a chain."""
    tab = harness.new_project("Twin Branch")
    session = harness.session_for(tab)
    _ordinary_edit(session, "Original edit")
    _advance(harness.recovery, harness.clock, 120.0)
    candidate = harness.recovery.observe().candidates[0]
    seen = {candidate.candidate_id}

    first = harness.restore_candidate(candidate.candidate_id)
    second = harness.restore_candidate(candidate.candidate_id)
    _ordinary_edit(harness.session_for(first), "Branch one edit")
    _ordinary_edit(harness.session_for(second), "Branch two edit")
    _advance(harness.recovery, harness.clock, 120.0)

    published = [
        item
        for item in harness.recovery.observe().candidates
        if item.candidate_id not in seen
    ]
    assert len(published) == 2
    assert published[0].source != published[1].source
    assert published[0].project_id == published[1].project_id
    assert published[0].source_path == published[1].source_path
    first_candidate_id = next(
        item.last_success_candidate_id
        for item in harness.recovery.observe().protections
        if item.tab_id == first.tab_id
    )
    assert first_candidate_id is not None
    second_candidate_id = next(
        item.candidate_id
        for item in published
        if item.candidate_id != first_candidate_id
    )

    driver = harness.driver()
    driver.open_recovery_dialog_from_menu()
    rows = driver.recovery_group_rows()
    assert len(rows) == 3
    # The two branches share name and path, so their rows are still distinct.
    assert len(set(rows)) == 3
    driver.close_recovery_dialog()

    closed_index = next(
        index
        for index, item in enumerate(
            harness.window.workspace.observe().tabs
        )
        if item.tab_id == first.tab_id
    )
    driver.close_tab_with_discard(closed_index, recovery="delete")
    harness.recovery.tick()

    first_source = next(
        item.source
        for item in published
        if item.candidate_id == first_candidate_id
    )
    second_source = next(
        item.source
        for item in published
        if item.candidate_id == second_candidate_id
    )
    guards = {
        item.candidate_id
        for item in harness.recovery.observe().candidates
        if item.source not in (first_source, second_source)
    }
    second_chain = [
        item
        for item in harness.recovery.observe().candidates
        if item.source == second_source
    ]
    assert not (
        harness.recovery._store.candidates_root / first_candidate_id
    ).is_dir()
    assert not [
        item
        for item in harness.recovery.observe().candidates
        if item.source == first_source
    ]
    # The surviving branch keeps at least its own unresolved copy, usable.
    assert second_chain
    assert all(
        item.state is RecoveryCandidateState.USABLE for item in second_chain
    )
    # The original document's chain is untouched as well.
    assert candidate.candidate_id in guards
    assert first_source != second_source
    # The other branch is still open with its own protection.
    assert second.tab_id in {
        item.tab_id for item in harness.window.workspace.observe().tabs
    }
    assert second.tab_id in {
        item.tab_id for item in harness.recovery.observe().protections
    }


def test_closing_a_reopened_tab_before_the_new_path_copy_exists(
    harness: _Harness,
) -> None:
    """Discard-delete of the reopened tab right after a Save As stays local."""
    tab = harness.new_project("Moved Window")
    session = harness.session_for(tab)
    _ordinary_edit(session, "Before move")
    _advance(harness.recovery, harness.clock, 120.0)
    before_move = harness.recovery.observe().candidates[0]

    target = harness.tmp_path / "Moved Window Elsewhere.movix"
    saved = harness.save_as(tab, target)
    assert saved.status.value == "committed", saved
    # No candidate for the new path exists yet: the moved tab is the only owner
    # of that document identity, and the old path can be reopened right away.
    assert {
        item.source_path
        for item in harness.recovery.observe().candidates
        if item.source_path is not None
    } == {harness.tmp_path / "Moved Window.movix"}

    reopened = harness.open_project(harness.tmp_path / "Moved Window.movix")
    _ordinary_edit(harness.session_for(reopened), "Reopened edit")
    current = next(
        item
        for item in harness.window.workspace.observe().tabs
        if item.tab_id == tab.tab_id
    )
    _ordinary_edit(harness.session_for(current), "Moved document edit")
    _advance(harness.recovery, harness.clock, 120.0)

    published = [
        item
        for item in harness.recovery.observe().candidates
        if item.candidate_id != before_move.candidate_id
    ]
    assert len(published) == 2
    moved_copy = next(item for item in published if item.source_path == target)
    reopened_copy = next(item for item in published if item.source_path != target)
    assert moved_copy.source == before_move.source
    assert reopened_copy.source != before_move.source

    driver = harness.driver()
    reopened_index = next(
        index
        for index, item in enumerate(harness.window.workspace.observe().tabs)
        if item.tab_id == reopened.tab_id
    )
    driver.close_tab_with_discard(reopened_index, recovery="delete")
    harness.recovery.tick()

    # The reopened tab and its copies are gone ...
    assert reopened.tab_id not in {
        item.tab_id for item in harness.window.workspace.observe().tabs
    }
    assert not [
        item
        for item in harness.recovery.observe().candidates
        if item.source == reopened_copy.source
    ]
    assert not (
        harness.recovery._store.candidates_root / reopened_copy.candidate_id
    ).is_dir()
    # ... while the moved tab, its copy and its payload are untouched.
    assert tab.tab_id in {
        item.tab_id for item in harness.window.workspace.observe().tabs
    }
    survivors = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert survivors[moved_copy.candidate_id] is RecoveryCandidateState.USABLE
    # The pre-move copy was proven covered by the Save As and is retained as
    # the moved chain's safety copy, untouched by the other tab's discard.
    assert (
        survivors[before_move.candidate_id]
        is RecoveryCandidateState.SUPERSEDED
    )
    assert (
        harness.recovery.load_candidate(moved_copy.candidate_id).project.name
        == "Moved Window"
    )
    assert harness.recovery.load_candidate(before_move.candidate_id)
    assert target.is_file()
