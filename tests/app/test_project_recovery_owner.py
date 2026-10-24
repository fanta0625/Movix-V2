"""Contract tests for recovery protection timing, retention and lifecycle."""

from __future__ import annotations

import threading
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    NewWorkspaceProjectRequest,
    ProjectRecoveryOwner,
    ProjectRecoveryPolicy,
    RecoveryCandidateState,
    RecoveryCleanupReport,
    RecoveryIssueCode,
    RecoveryProtectionState,
    SaveWorkspaceProjectRequest,
    Workspace,
)
from movix.app.project_recovery import RecoveryOperationError
from movix.app.project_storage import (
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    _StandardLibraryPreparedProjectStorage,
)
from movix.core import (
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.editing import (
    AddTrackEdit,
    DeleteClipEdit,
    ProjectEditRequest,
    RenameTrackEdit,
    ReplaceProgramSettingsEdit,
)


class _Clock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.value = start

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class _FailingStorage:
    """Explicit publication port that always fails before writing."""

    def __init__(self, error: ProjectStorageError) -> None:
        self.error = error
        self.calls = 0

    def prepare_publication(self, request: object) -> object:
        self.calls += 1
        raise self.error

    def publish_prepared(self, plan: object) -> object:  # pragma: no cover
        raise AssertionError("a failed preparation cannot be published")

    def discard_prepared(self, plan: object) -> None:  # pragma: no cover
        return None


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(25, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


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


class _Harness:
    def __init__(
        self,
        tmp_path: Path,
        *,
        policy: ProjectRecoveryPolicy | None = None,
        storage: object | None = None,
    ) -> None:
        self.clock = _Clock()
        self.recovery = ProjectRecoveryOwner(
            root=tmp_path / "recovery",
            policy=policy,
            _storage=storage,  # type: ignore[arg-type]
            _monotonic=self.clock,
            _wall_clock=lambda: 1_700_000_000.0 + (self.clock.value - 1_000.0),
        )
        self.workspace = Workspace(_project_recovery=self.recovery)
        self.tmp_path = tmp_path

    def new_project(self, name: str) -> tuple[str, str, object]:
        result = self.workspace.new_project(
            NewWorkspaceProjectRequest(
                project_name=name,
                sequence_name="Sequence",
                timeline_name="Timeline",
                target=self.tmp_path / f"{name}.movix",
                replace_existing=False,
                program_settings=_settings(),
                expected_workspace_revision=(
                    self.workspace.observe().workspace_revision
                ),
            )
        )
        assert result.status.value == "committed"
        state = self.workspace.observe()
        tab = next(item for item in state.tabs if item.display_name == name)
        session = self.workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        return tab.tab_id, tab.session_id, session

    @staticmethod
    def edit(session: object, name: str = "Rename track") -> None:
        """Apply one ordinary (non-important) persistent mutation."""
        edit_session = session.editing  # type: ignore[attr-defined]
        observation = session.observe()  # type: ignore[attr-defined]
        current = observation.project.sequence.program_settings
        changed = ProgramSettings(
            current.edit_rate,
            ProgramCanvas(
                current.canvas.width_pixels + 2,
                current.canvas.height_pixels,
                current.canvas.pixel_aspect_ratio,
            ),
        )
        result = edit_session.execute(
            ProjectEditRequest(
                observation.editing.version,
                (ReplaceProgramSettingsEdit(changed),),
                name,
            )
        )
        assert result.status.value == "committed"

    @staticmethod
    def structural_edit(session: object, name: str = "Add track") -> None:
        """Apply one important persistent mutation (track structure change)."""
        edit_session = session.editing  # type: ignore[attr-defined]
        observation = session.observe()  # type: ignore[attr-defined]
        result = edit_session.execute(
            ProjectEditRequest(
                observation.editing.version,
                (AddTrackEdit(TrackKind.MEDIA, name, f"track-{name}"),),
                name,
            )
        )
        assert result.status.value == "committed"

    def tick(self, seconds: float = 0.0) -> None:
        self.clock.advance(seconds)
        self.recovery.tick()
        assert self.recovery.flush(10.0)
        self.recovery.tick()

    def advance(self, seconds: float) -> None:
        """Move the injected clock without settling the writer."""
        self.clock.advance(seconds)

    def tick_only(self) -> None:
        """One owner tick; the caller decides when the writer settles."""
        self.recovery.tick()

    def protection(self, index: int = 0) -> object:
        return self.recovery.observe().protections[index]

    def save(self, tab_id: str, session_id: str) -> object:
        tab = next(
            item
            for item in self.workspace.observe().tabs
            if item.tab_id == tab_id
        )
        result = self.workspace.save_project(
            SaveWorkspaceProjectRequest(
                tab_id=tab.tab_id,
                session_id=session_id,
                expected_tab_revision=tab.tab_revision,
                expected_session_revision=tab.session_revision,
                expected_project_revision=tab.project_revision,
            )
        )
        self.recovery.tick()
        return result

    def close(self) -> None:
        self.recovery.close(timeout=5.0)


@pytest.fixture()
def harness(tmp_path: Path) -> _Harness:
    instance = _Harness(tmp_path)
    yield instance
    instance.close()


def test_first_candidate_forms_within_the_two_minute_boundary(
    harness: _Harness,
) -> None:
    _tab_id, _session_id, session = harness.new_project("Timing")
    harness.edit(session)

    harness.tick(119.0)
    assert harness.recovery.observe().candidates == ()

    harness.tick(1.0)
    state = harness.recovery.observe()
    assert len(state.candidates) == 1
    assert state.candidates[0].state is RecoveryCandidateState.USABLE
    protection = state.protections[0]
    assert protection.state is RecoveryProtectionState.PROTECTED
    assert protection.last_success_time is not None


def test_clean_project_is_never_protected(harness: _Harness) -> None:
    harness.new_project("Clean")
    harness.tick(600.0)
    assert harness.recovery.observe().candidates == ()
    assert (
        harness.recovery.observe().protections[0].state
        is RecoveryProtectionState.IDLE
    )


def test_periodic_protection_repeats_every_five_minutes(
    harness: _Harness,
) -> None:
    _tab_id, _session_id, session = harness.new_project("Periodic")
    harness.edit(session)
    harness.tick(120.0)
    first = harness.recovery.observe().candidates[0]

    harness.tick(299.0)
    assert len(harness.recovery.observe().candidates) == 1

    harness.tick(1.0)
    candidates = harness.recovery.observe().candidates
    assert len(candidates) == 2
    assert candidates[0].candidate_id != first.candidate_id


def test_high_frequency_edits_are_merged_into_one_protection_point(
    harness: _Harness,
) -> None:
    _tab_id, _session_id, session = harness.new_project("Throttle")
    harness.edit(session, "First")
    for _ in range(29):
        harness.tick(4.0)
    assert harness.recovery.observe().candidates == ()
    harness.edit(session, "Second")
    for _ in range(6):
        harness.tick(4.0)
    state = harness.recovery.observe()
    assert len(state.candidates) == 1
    assert state.candidates[0].snapshot_time is not None


def test_important_mutation_protects_after_the_quiet_window(
    harness: _Harness,
) -> None:
    _tab_id, _session_id, session = harness.new_project("Important")
    harness.edit(session, "Seed")
    harness.tick(120.0)
    assert len(harness.recovery.observe().candidates) == 1

    # An important structural mutation is protected 30 s after it went quiet,
    # and never earlier than the 2-minute minimum interval between candidates.
    harness.structural_edit(session, "Structural")
    harness.tick(29.0)
    assert len(harness.recovery.observe().candidates) == 1
    harness.tick(1.0)
    assert len(harness.recovery.observe().candidates) == 1
    harness.tick(91.0)
    assert len(harness.recovery.observe().candidates) == 2


def test_two_dirty_tabs_are_protected_independently(
    harness: _Harness,
) -> None:
    first_tab, first_session_id, first = harness.new_project("First")
    second_tab, second_session_id, second = harness.new_project("Second")
    harness.edit(first, "One")
    harness.edit(second, "Two")

    harness.tick(120.0)

    state = harness.recovery.observe()
    assert len(state.candidates) == 2
    assert {candidate.display_name for candidate in state.candidates} == {
        "First",
        "Second",
    }
    protections = {item.session_id: item for item in state.protections}
    assert set(protections) == {first_session_id, second_session_id}
    assert all(
        item.state is RecoveryProtectionState.PROTECTED
        for item in protections.values()
    )
    assert {item.tab_id for item in state.protections} == {
        first_tab,
        second_tab,
    }


def test_save_marks_only_the_provably_covered_candidate(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project("Covered")
    harness.edit(session, "Alpha")
    harness.tick(120.0)
    covered = harness.recovery.observe().candidates[0]

    tab = next(
        item
        for item in harness.workspace.observe().tabs
        if item.tab_id == tab_id
    )
    saved = harness.workspace.save_project(
        SaveWorkspaceProjectRequest(
            tab_id=tab.tab_id,
            session_id=session_id,
            expected_tab_revision=tab.tab_revision,
            expected_session_revision=tab.session_revision,
            expected_project_revision=tab.project_revision,
        )
    )
    assert saved.status.value == "committed"
    harness.recovery.tick()
    entry = next(
        item
        for item in harness.recovery.observe().candidates
        if item.candidate_id == covered.candidate_id
    )
    assert entry.state is RecoveryCandidateState.SUPERSEDED
    assert entry.issue is RecoveryIssueCode.SUPERSEDED_BY_SAVE

    # Editing after the save starts a new dirty episode that is protected
    # within the two-minute promise, and it stays an unresolved candidate.
    harness.edit(session, "Beta")
    harness.tick(120.0)
    open_candidates = [
        item
        for item in harness.recovery.observe().candidates
        if item.state is RecoveryCandidateState.USABLE
    ]
    assert len(open_candidates) == 1
    assert open_candidates[0].candidate_id != covered.candidate_id
    assert open_candidates[0].saved_baseline_sha256 is not None


def test_discarding_a_dirty_tab_retains_its_candidates_as_abandoned(
    harness: _Harness,
) -> None:
    _tab_id, session_id, session = harness.new_project("Abandoned")
    harness.edit(session)
    harness.tick(120.0)

    harness.recovery._unregister_session(session_id, discarded=True)

    state = harness.recovery.observe()
    assert state.protections == ()
    assert state.candidates[0].state is RecoveryCandidateState.ABANDONED
    assert state.candidates[0].issue is RecoveryIssueCode.ABANDONED_RETAINED


def test_write_failure_reports_protection_not_updated_with_retry(
    tmp_path: Path,
) -> None:
    error = ProjectStorageError(
        ProjectStorageErrorCode.DISK_FULL,
        "no space",
        ProjectStoragePhase.WRITE,
        "recovery-op",
    )
    storage = _FailingStorage(error)
    harness = _Harness(tmp_path, storage=storage)
    try:
        tab_id, _session_id, session = harness.new_project("Failing")
        harness.edit(session)
        harness.tick(120.0)

        state = harness.recovery.observe()
        assert state.candidates == ()
        protection = state.protections[0]
        assert protection.state in (
            RecoveryProtectionState.NOT_UPDATED,
            RecoveryProtectionState.BLOCKED,
        )
        assert protection.issue is RecoveryIssueCode.DISK_FULL
        assert protection.last_success_time is None

        # A failed attempt is not retried once per ticker wake-up.
        attempts = storage.calls
        harness.tick(5.0)
        assert storage.calls == attempts

        assert harness.recovery.retry_protection(tab_id=tab_id) is True
        assert harness.recovery.flush(10.0)
        assert storage.calls > attempts
    finally:
        harness.close()


def test_safe_free_space_stops_new_writes_and_reports_blocked(
    harness: _Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _tab_id, _session_id, session = harness.new_project("Blocked")
    harness.edit(session)
    monkeypatch.setattr(
        harness.recovery._store,
        "free_space",
        lambda: (1, 10 * 1024**3),
    )

    harness.tick(120.0)

    state = harness.recovery.observe()
    assert state.candidates == ()
    assert state.blocked_issue is RecoveryIssueCode.SAFE_FREE_SPACE_LOW
    assert (
        state.protections[0].state is RecoveryProtectionState.BLOCKED
    )


def test_per_project_candidate_limit_trims_the_oldest_unprotected_copy(
    tmp_path: Path,
) -> None:
    policy = ProjectRecoveryPolicy(
        max_candidates_per_project=3,
        max_candidates_total=80,
        periodic_interval_seconds=60.0,
        first_candidate_delay_seconds=10.0,
    )
    harness = _Harness(tmp_path, policy=policy)
    try:
        _tab_id, _session_id, session = harness.new_project("Limit")
        harness.edit(session)
        for index in range(6):
            harness.tick(120.0)
            assert (
                harness.recovery.observe().usage.candidate_count <= 3
            ), index
        state = harness.recovery.observe()
        assert state.usage.candidate_count == 3
        usable = [
            candidate
            for candidate in state.candidates
            if candidate.state is RecoveryCandidateState.USABLE
        ]
        newest = max(usable, key=lambda item: item.snapshot_time)
        assert any(
            candidate.candidate_id == newest.candidate_id
            for candidate in state.candidates
        )
    finally:
        harness.close()


def test_global_candidate_limit_keeps_each_projects_newest_usable_copy(
    tmp_path: Path,
) -> None:
    policy = ProjectRecoveryPolicy(
        max_candidates_per_project=8,
        max_candidates_total=3,
        periodic_interval_seconds=60.0,
        first_candidate_delay_seconds=10.0,
    )
    harness = _Harness(tmp_path, policy=policy)
    try:
        _first_tab, _first_session, first = harness.new_project("First")
        _second_tab, _second_session, second = harness.new_project("Second")
        harness.edit(first, "First edit")
        harness.edit(second, "Second edit")
        for _ in range(4):
            harness.tick(120.0)
        state = harness.recovery.observe()
        assert state.usage.candidate_count <= 3
        usable_names = [
            candidate.display_name
            for candidate in state.candidates
            if candidate.state is RecoveryCandidateState.USABLE
        ]
        assert set(usable_names) == {"First", "Second"}
    finally:
        harness.close()


def test_cleanup_all_only_deletes_owned_recovery_content(
    harness: _Harness,
    tmp_path: Path,
) -> None:
    _tab_id, _session_id, session = harness.new_project("Owned")
    harness.edit(session)
    harness.tick(120.0)
    project_file = tmp_path / "Owned.movix"
    assert project_file.is_file()
    before = project_file.read_bytes()

    report = harness.recovery.cleanup_all()

    assert isinstance(report, RecoveryCleanupReport)
    assert report.deleted_count == 1
    assert harness.recovery.observe().candidates == ()
    assert project_file.read_bytes() == before


def test_late_write_after_close_does_not_resurrect_protection(
    harness: _Harness,
) -> None:
    _tab_id, session_id, session = harness.new_project("Late")
    harness.edit(session)
    # Advance far enough that the owner captures, then unregister before the
    # result is adopted: the late outcome must not create a claim.
    harness.clock.advance(120.0)
    harness.recovery.tick()
    before = harness.recovery.observe()
    assert before.protections[0].state in (
        RecoveryProtectionState.PENDING,
        RecoveryProtectionState.PROTECTED,
    )
    harness.recovery._unregister_session(session_id, discarded=False)
    assert harness.recovery.flush(10.0)
    harness.recovery.tick()
    after = harness.recovery.observe()
    assert after.protections == ()
    assert all(
        candidate.state is not RecoveryCandidateState.USABLE
        or candidate.project_id
        for candidate in after.candidates
    )


def test_inactive_application_takes_a_best_effort_candidate(
    harness: _Harness,
) -> None:
    _tab_id, _session_id, session = harness.new_project("Inactive")
    harness.edit(session)
    harness.clock.advance(59.0)
    harness.recovery.note_application_inactive()
    harness.recovery.flush(10.0)
    assert harness.recovery.observe().candidates == ()

    harness.clock.advance(1.0)
    harness.recovery.note_application_inactive()
    assert harness.recovery.flush(10.0)
    harness.recovery.tick()
    assert len(harness.recovery.observe().candidates) == 1


def test_bulk_delete_is_classified_as_an_important_mutation() -> None:
    from movix.app.project_session import _request_is_important_mutation

    class _Request:
        operations = (DeleteClipEdit("clip-1"),)

    assert _request_is_important_mutation(_Request())  # type: ignore[arg-type]

    class _Ordinary:
        operations = (RenameTrackEdit("track-1", "x"),)

    assert not _request_is_important_mutation(_Ordinary())  # type: ignore[arg-type]


def test_recovery_error_is_typed_for_the_product_surface() -> None:
    error = RecoveryOperationError(
        RecoveryIssueCode.PAYLOAD_MISSING,
        "missing",
        candidate_id="a" * 32,
    )
    assert error.code is RecoveryIssueCode.PAYLOAD_MISSING
    assert error.candidate_id == "a" * 32
    assert str(error) == "missing"


# -- product deadline vs. I/O timeout ------------------------------------


def test_first_deadline_is_reported_while_the_write_is_still_running(
    tmp_path: Path,
) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        _tab_id, _session_id, session = harness.new_project("Slow")
        harness.edit(session)
        harness.advance(120.0)
        harness.tick_only()
        assert storage.entered.wait(10.0)

        # At the boundary the attempt is running: nothing is claimed yet.
        assert (
            harness.protection().state is RecoveryProtectionState.PENDING
        )
        assert harness.protection().issue is None

        harness.advance(1.0)
        harness.tick_only()
        protection = harness.protection()
        assert protection.state is RecoveryProtectionState.NOT_UPDATED
        assert protection.issue is RecoveryIssueCode.PROTECTION_STALE
        assert protection.last_success_time is None
        # The write itself is untouched by the degraded projection.
        assert not storage.gate.is_set()
        assert harness.recovery.observe().candidates == ()

        storage.gate.set()
        assert harness.recovery.flush(20.0)
        harness.tick_only()
        protection = harness.protection()
        assert protection.state is RecoveryProtectionState.PROTECTED
        assert protection.last_success_time is not None
        assert protection.issue is None
        assert len(harness.recovery.observe().candidates) == 1
    finally:
        storage.gate.set()
        harness.close()


def test_periodic_deadline_is_reported_and_restored_by_a_late_success(
    tmp_path: Path,
) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        _tab_id, _session_id, session = harness.new_project("Periodic Slow")
        harness.edit(session)
        storage.gate.set()
        harness.tick(120.0)
        first_success = harness.protection().last_success_time
        assert first_success is not None

        harness.edit(session, "More work")
        storage.gate.clear()
        harness.advance(300.0)
        harness.tick_only()
        assert storage.entered.wait(10.0)
        assert (
            harness.protection().state is RecoveryProtectionState.PROTECTED
        )

        harness.advance(1.0)
        harness.tick_only()
        protection = harness.protection()
        assert protection.state is RecoveryProtectionState.NOT_UPDATED
        assert protection.issue is RecoveryIssueCode.PROTECTION_STALE
        assert protection.last_success_time == first_success

        storage.gate.set()
        assert harness.recovery.flush(20.0)
        harness.tick_only()
        protection = harness.protection()
        assert protection.state is RecoveryProtectionState.PROTECTED
        assert protection.last_success_time != first_success
        assert protection.issue is None
    finally:
        storage.gate.set()
        harness.close()


def test_write_timeout_stays_independent_of_the_product_deadline(
    tmp_path: Path,
) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        _tab_id, _session_id, session = harness.new_project("Timeout")
        harness.edit(session)
        harness.advance(120.0)
        harness.tick_only()
        assert storage.entered.wait(10.0)

        harness.advance(1.0)
        harness.tick_only()
        assert harness.protection().state is RecoveryProtectionState.NOT_UPDATED

        # Well past the unrelated 120 s I/O budget: the attempt is still
        # observed, so the late success restores the projection.
        harness.advance(200.0)
        harness.tick_only()
        protection = harness.protection()
        assert protection.state is RecoveryProtectionState.NOT_UPDATED
        assert protection.issue is RecoveryIssueCode.PROTECTION_STALE

        storage.gate.set()
        assert harness.recovery.flush(20.0)
        harness.tick_only()
        protection = harness.protection()
        assert protection.state is RecoveryProtectionState.PROTECTED
        assert protection.issue is None
    finally:
        storage.gate.set()
        harness.close()


def test_queued_tab_keeps_its_own_deadline(tmp_path: Path) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        first_tab, _first_session_id, first = harness.new_project("Queue First")
        second_tab, _second_session_id, second = harness.new_project("Queue Second")
        harness.edit(first, "First work")
        harness.advance(100.0)
        harness.edit(second, "Second work")

        # First tab reaches its two-minute boundary and occupies the writer.
        harness.advance(20.0)
        harness.tick_only()
        assert storage.entered.wait(10.0)
        harness.advance(1.0)
        harness.tick_only()

        protections = {
            item.tab_id: item for item in harness.recovery.observe().protections
        }
        assert (
            protections[first_tab].state is RecoveryProtectionState.NOT_UPDATED
        )
        # The second tab is still inside its own promise.
        assert protections[second_tab].state is RecoveryProtectionState.PENDING
        assert protections[second_tab].issue is None

        storage.gate.set()
        assert harness.recovery.flush(20.0)
        harness.tick(120.0)
        protections = {
            item.tab_id: item for item in harness.recovery.observe().protections
        }
        assert (
            protections[first_tab].state is RecoveryProtectionState.PROTECTED
        )
        assert (
            protections[second_tab].state is RecoveryProtectionState.PROTECTED
        )
        assert (
            protections[first_tab].last_success_time
            is not None
        )
        names = {item.display_name for item in harness.recovery.observe().candidates}
        assert names == {"Queue First", "Queue Second"}
    finally:
        storage.gate.set()
        harness.close()


def test_save_starts_a_new_dirty_episode_with_its_own_two_minute_deadline(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project("Episode")
    harness.edit(session)
    harness.tick(120.0)
    assert len(harness.recovery.observe().candidates) == 1

    tab = next(
        item
        for item in harness.workspace.observe().tabs
        if item.tab_id == tab_id
    )
    saved = harness.workspace.save_project(
        SaveWorkspaceProjectRequest(
            tab_id=tab.tab_id,
            session_id=session_id,
            expected_tab_revision=tab.tab_revision,
            expected_session_revision=tab.session_revision,
            expected_project_revision=tab.project_revision,
        )
    )
    assert saved.status.value == "committed"
    harness.recovery.tick()

    harness.edit(session, "After the save")
    harness.tick(119.0)
    assert len(harness.recovery.observe().candidates) == 1
    harness.tick(1.0)
    assert len(harness.recovery.observe().candidates) == 2
    protection = harness.protection()
    assert protection.state is RecoveryProtectionState.PROTECTED


def test_protection_failure_never_changes_project_history_or_dirty(
    tmp_path: Path,
) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        _tab_id, _session_id, session = harness.new_project("Unaffected")
        harness.edit(session)
        before = session.observe()
        harness.advance(120.0)
        harness.tick_only()
        assert storage.entered.wait(10.0)
        harness.advance(1.0)
        harness.tick_only()
        after = session.observe()

        assert harness.protection().state is RecoveryProtectionState.NOT_UPDATED
        assert after.state.is_dirty is True
        assert after.state.project_revision == before.state.project_revision
        assert after.state.session_revision == before.state.session_revision
        assert after.state.status == before.state.status
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.editing.history.cursor == before.editing.history.cursor
        assert create_project_semantic_snapshot(
            after.project
        ) == create_project_semantic_snapshot(before.project)
    finally:
        storage.gate.set()
        harness.close()


# -- asynchronous attribution to the capture-time episode -----------------
#
# A write is captured from one dirty episode. When it settles after a Save and
# a new edit, the copy belongs to the episode it was taken from: it may be kept
# (and given the life cycle its content deserves) but it must never become the
# new episode's protection claim, clear that episode's degraded projection or
# postpone its own two-minute promise.


def _block_episode_one_write(
    harness: _Harness,
    storage: _DelayedStorage,
    session: object,
) -> object:
    """Edit, reach the first boundary, and hold the writer inside the job."""
    harness.edit(session, "First episode")
    harness.advance(120.0)
    harness.tick_only()
    assert storage.entered.wait(10.0)
    return harness.protection()


def test_late_write_of_an_older_episode_never_protects_the_new_episode(
    tmp_path: Path,
) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        tab_id, session_id, session = harness.new_project("Episodes")
        _block_episode_one_write(harness, storage, session)

        saved = harness.save(tab_id, session_id)
        assert saved.status.value == "committed", saved
        harness.edit(session, "Second episode")
        second_episode_start = harness.clock.value

        # The new episode reaches its own two-minute boundary while the old
        # write is still inside the writer: the promise is reported broken.
        harness.advance(121.0)
        harness.tick_only()
        assert harness.protection().state is RecoveryProtectionState.NOT_UPDATED
        assert (
            harness.protection().issue is RecoveryIssueCode.PROTECTION_STALE
        )

        # The old capture finally lands. It is a real copy of the pre-Save
        # content, so it is kept and covered by that Save ...
        storage.gate.set()
        assert harness.recovery.flush(20.0)
        harness.tick_only()
        protection = harness.protection()
        assert protection.last_success_time is not None
        candidates = harness.recovery.observe().candidates
        assert len(candidates) == 1
        assert candidates[0].state is RecoveryCandidateState.SUPERSEDED

        # ... but it does not speak for the new episode.
        assert protection.state is RecoveryProtectionState.NOT_UPDATED
        assert protection.issue is RecoveryIssueCode.PROTECTION_STALE

        # The new episode's own first copy follows its own schedule: it is due
        # at its two-minute boundary, not one period later.
        assert harness.clock.value - second_episode_start >= 120.0
        harness.tick_only()
        assert harness.recovery.flush(20.0)
        harness.tick_only()
        candidates = harness.recovery.observe().candidates
        assert len(candidates) == 2
        fresh = next(item for item in candidates if item.state is (
            RecoveryCandidateState.USABLE
        ))
        protection = harness.protection()
        assert protection.state is RecoveryProtectionState.PROTECTED
        assert protection.last_success_candidate_id == fresh.candidate_id
        assert protection.issue is None
    finally:
        storage.gate.set()
        harness.close()


def test_late_write_never_clears_the_new_episodes_degraded_projection(
    tmp_path: Path,
) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        tab_id, session_id, session = harness.new_project("Degraded")
        _block_episode_one_write(harness, storage, session)
        assert harness.save(tab_id, session_id).status.value == "committed"
        harness.edit(session, "Second episode")
        harness.advance(121.0)
        harness.tick_only()
        before = harness.protection()
        assert before.state is RecoveryProtectionState.NOT_UPDATED

        storage.gate.set()
        assert harness.recovery.flush(20.0)
        harness.tick_only()

        after = harness.protection()
        assert after.state is RecoveryProtectionState.NOT_UPDATED
        assert after.issue is RecoveryIssueCode.PROTECTION_STALE
        # The projection still points at the new episode, not at the old copy.
        assert after.next_due_time is not None
        assert harness.recovery.observe().candidates[0].state is (
            RecoveryCandidateState.SUPERSEDED
        )
    finally:
        storage.gate.set()
        harness.close()


def test_retry_after_a_late_outcome_uses_the_current_episode(
    tmp_path: Path,
) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        tab_id, session_id, session = harness.new_project("Retry")
        _block_episode_one_write(harness, storage, session)
        assert harness.save(tab_id, session_id).status.value == "committed"
        harness.edit(session, "Second episode")
        harness.advance(121.0)
        harness.tick_only()
        storage.gate.set()
        assert harness.recovery.flush(20.0)
        harness.tick_only()
        assert harness.protection().state is RecoveryProtectionState.NOT_UPDATED

        assert harness.recovery.retry_protection(tab_id=tab_id) is True
        assert harness.recovery.flush(20.0)
        harness.tick_only()

        protection = harness.protection()
        assert protection.state is RecoveryProtectionState.PROTECTED
        assert protection.issue is None
        assert any(
            item.state is RecoveryCandidateState.USABLE
            for item in harness.recovery.observe().candidates
        )
    finally:
        storage.gate.set()
        harness.close()


def test_important_change_keeps_its_early_trigger_while_a_write_is_late(
    tmp_path: Path,
) -> None:
    storage = _DelayedStorage()
    harness = _Harness(tmp_path, storage=storage)
    try:
        tab_id, session_id, session = harness.new_project("Important Episodes")
        _block_episode_one_write(harness, storage, session)
        assert harness.save(tab_id, session_id).status.value == "committed"
        # An important structural mutation opens the new episode with its own
        # quiet window; it must survive the old write landing late.
        harness.structural_edit(session, "Structural")
        harness.advance(31.0)
        harness.tick_only()

        storage.gate.set()
        assert harness.recovery.flush(20.0)
        harness.tick_only()
        stale = harness.recovery.observe().candidates[0]

        # The new episode still gets its own copy on its own schedule (two
        # minutes, not one five-minute period) and it is a different snapshot.
        harness.advance(210.0)
        harness.tick_only()
        assert harness.recovery.flush(20.0)
        harness.tick_only()

        candidates = harness.recovery.observe().candidates
        assert len(candidates) == 2
        fresh = next(
            item
            for item in candidates
            if item.candidate_id != stale.candidate_id
        )
        assert fresh.state is RecoveryCandidateState.USABLE
        assert fresh.content_sha256 != stale.content_sha256
    finally:
        storage.gate.set()
        harness.close()
