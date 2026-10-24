"""Regressions for recovery retention: incomplete publications and lifecycle.

Two independently reviewed defects are pinned here:

* a complete candidate whose payload digest was *not yet verified* because the
  bounded scan budget deferred it must never be treated as an interrupted
  publication and deleted;
* the seven-day life-cycle window of a covered or explicitly abandoned copy is
  measured from the Save/Discard event that produced it, only the newest copy
  of each chain is retained, and an unresolved edit is never released by that
  policy.
"""

from __future__ import annotations

import os
import time
from fractions import Fraction
from pathlib import Path
from typing import Iterator
from uuid import uuid4

import pytest

from movix.app import (
    DocumentSourceKind,
    NewWorkspaceProjectRequest,
    ProjectRecoveryOwner,
    ProjectRecoveryPolicy,
    RecoveryCandidateState,
    RecoveryIssueCode,
    SaveWorkspaceProjectRequest,
    Workspace,
)
from movix.app.project_storage import (
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
)
from movix.core import (
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    TrackKind,
)
from movix.editing import (
    AddTrackEdit,
    ProjectEditRequest,
    ReplaceProgramSettingsEdit,
)

_DAY = 24.0 * 60.0 * 60.0
_LIFECYCLE_WINDOW = 7.0 * _DAY


class _Clocks:
    """Independent monotonic and wall clocks, both drivable by the test."""

    def __init__(self) -> None:
        self.monotonic = 1_000.0
        self.wall = time.time()

    def mono(self) -> float:
        return self.monotonic

    def wall_clock(self) -> float:
        return self.wall

    def advance(self, seconds: float) -> None:
        self.monotonic += seconds
        self.wall += seconds

    def advance_wall(self, seconds: float) -> None:
        self.wall += seconds


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(25, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


class _Harness:
    def __init__(
        self,
        tmp_path: Path,
        *,
        policy: ProjectRecoveryPolicy | None = None,
    ) -> None:
        self.tmp_path = tmp_path
        self.clocks = _Clocks()
        self.recovery = ProjectRecoveryOwner(
            root=tmp_path / "recovery",
            policy=policy,
            _monotonic=self.clocks.mono,
            _wall_clock=self.clocks.wall_clock,
        )
        self.workspace = Workspace(_project_recovery=self.recovery)

    def new_project(self, name: str = "Retention") -> tuple[str, str, object]:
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
    def edit(session: object, name: str = "Edit") -> None:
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
        result = session.editing.execute(  # type: ignore[attr-defined]
            ProjectEditRequest(
                observation.editing.version,
                (ReplaceProgramSettingsEdit(changed),),
                name,
            )
        )
        assert result.status.value == "committed"

    @staticmethod
    def structural_edit(session: object, name: str = "Structural") -> None:
        """Apply one important persistent mutation (track structure change)."""
        observation = session.observe()  # type: ignore[attr-defined]
        result = session.editing.execute(  # type: ignore[attr-defined]
            ProjectEditRequest(
                observation.editing.version,
                (AddTrackEdit(TrackKind.MEDIA, name, f"track-{name}"),),
                name,
            )
        )
        assert result.status.value == "committed"

    def tick(self, seconds: float = 0.0) -> None:
        self.clocks.advance(seconds)
        self.recovery.tick()
        assert self.recovery.flush(10.0)
        self.recovery.tick()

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
def harness(tmp_path: Path) -> Iterator[_Harness]:
    instance = _Harness(tmp_path)
    yield instance
    instance.close()


def _age_directory(directory: Path, *, seconds: float) -> None:
    """Move one candidate directory behind the partial grace window."""
    stamped = time.time() - seconds
    os.utime(directory, (stamped, stamped))


def _state(harness: _Harness) -> tuple[RecoveryCandidateState, object]:
    entry = harness.recovery.observe().candidates[0]
    return entry.state, entry.issue


# -- incomplete publication vs. deferred verification --------------------


def _partial_grace(harness: _Harness) -> float:
    return harness.recovery._policy.partial_grace_seconds


def test_deferred_verification_is_not_an_interrupted_publication(
    tmp_path: Path,
) -> None:
    harness = _Harness(
        tmp_path,
        policy=ProjectRecoveryPolicy(max_scan_verification_bytes=1),
    )
    try:
        _tab, _session_id, session = harness.new_project()
        harness.edit(session)
        harness.tick(120.0)

        state, issue = _state(harness)
        assert state is RecoveryCandidateState.PENDING
        assert issue is RecoveryIssueCode.VERIFY_IN_PROGRESS
        candidate = harness.recovery.observe().candidates[0]
        assert candidate.recoverable

        # The directory is older than the partial grace window. It is still a
        # complete candidate: the manifest and the payload are both present.
        directory = harness.recovery._store.candidates_root / candidate.candidate_id
        _age_directory(directory, seconds=_partial_grace(harness) + 60.0)

        report = harness.recovery.cleanup_automatic()

        assert report.deleted_count == 0
        assert directory.is_dir()
        assert (directory / "candidate.json").is_file()
        survivors = harness.recovery.observe().candidates
        assert [item.candidate_id for item in survivors] == [
            candidate.candidate_id
        ]
    finally:
        harness.close()


def test_unverified_candidates_are_not_deleted_by_repeated_scans_and_cleanup(
    tmp_path: Path,
) -> None:
    harness = _Harness(
        tmp_path,
        policy=ProjectRecoveryPolicy(max_scan_verification_bytes=1),
    )
    try:
        _tab, _session_id, session = harness.new_project()
        harness.edit(session)
        harness.tick(120.0)
        candidate = harness.recovery.observe().candidates[0]
        directory = harness.recovery._store.candidates_root / candidate.candidate_id
        _age_directory(directory, seconds=_partial_grace(harness) + 60.0)

        for _ in range(5):
            harness.recovery.refresh()
            assert harness.recovery.cleanup_automatic().deleted_count == 0

        assert directory.is_dir()
        content = harness.recovery.load_candidate(candidate.candidate_id)
        assert content.project.name == "Retention"
    finally:
        harness.close()


def test_unverified_candidate_survives_a_full_safe_free_space_shortage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = _Harness(
        tmp_path,
        policy=ProjectRecoveryPolicy(max_scan_verification_bytes=1),
    )
    try:
        _tab, _session_id, session = harness.new_project()
        harness.edit(session)
        harness.tick(120.0)
        candidate = harness.recovery.observe().candidates[0]
        directory = harness.recovery._store.candidates_root / candidate.candidate_id
        _age_directory(directory, seconds=_partial_grace(harness) + 60.0)
        monkeypatch.setattr(
            harness.recovery._store,
            "free_space",
            lambda: (1, 10 * 1024**3),
        )

        harness.recovery.refresh()
        report = harness.recovery.cleanup_automatic()

        # The only candidate of the chain stays: it is an unresolved copy and
        # not an incomplete publication, even with no safe free space.
        assert report.deleted_count == 0
        assert directory.is_dir()
    finally:
        harness.close()


def test_incomplete_publication_is_still_cleaned_after_the_grace_window(
    tmp_path: Path,
) -> None:
    harness = _Harness(tmp_path)
    try:
        harness.recovery._store.prepare_directories()
        candidates_root = harness.recovery._store.candidates_root
        fresh = candidates_root / uuid4().hex
        fresh.mkdir()
        (fresh / "project.movix.json").write_bytes(b"{}")
        stale = candidates_root / uuid4().hex
        stale.mkdir()
        (stale / "project.movix.json").write_bytes(b"{}")
        _age_directory(stale, seconds=_partial_grace(harness) + 60.0)

        harness.recovery.refresh()
        assert harness.recovery.observe().usage.partial_count == 2

        report = harness.recovery.cleanup_automatic()

        assert report.deleted_count == 1
        assert not stale.is_dir()
        assert fresh.is_dir()
    finally:
        harness.close()


# -- life-cycle retention -------------------------------------------------


def test_covered_candidate_gets_a_full_window_from_the_save_event(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project()
    harness.edit(session)
    harness.tick(120.0)
    covered = harness.recovery.observe().candidates[0]

    # The snapshot is three weeks old when the user saves it today.
    harness.clocks.advance_wall(20.0 * _DAY)
    saved = harness.save(tab_id, session_id)
    assert saved.status.value == "committed"

    state, issue = _state(harness)
    assert state is RecoveryCandidateState.SUPERSEDED
    assert issue is RecoveryIssueCode.SUPERSEDED_BY_SAVE
    assert harness.recovery.observe().candidates[0].recoverable

    assert harness.recovery.cleanup_automatic().deleted_count == 0
    assert harness.recovery.observe().candidates[0].candidate_id == (
        covered.candidate_id
    )
    # The retained safety copy can still be reviewed and recovered.
    content = harness.recovery.load_candidate(covered.candidate_id)
    assert content.project.name == "Retention"


def test_covered_copy_is_released_after_its_own_seven_day_window(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project()
    harness.edit(session)
    harness.tick(120.0)
    harness.save(tab_id, session_id)

    harness.clocks.advance_wall(_LIFECYCLE_WINDOW)
    harness.recovery.refresh()
    assert harness.recovery.cleanup_automatic().deleted_count == 0

    harness.clocks.advance_wall(1.0)
    harness.recovery.refresh()
    report = harness.recovery.cleanup_automatic()
    assert report.deleted_count == 1
    assert harness.recovery.observe().candidates == ()


def test_only_the_newest_covered_copy_of_a_source_is_retained(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project()
    harness.edit(session, "First")
    harness.tick(120.0)
    first = harness.recovery.observe().candidates[0]
    harness.save(tab_id, session_id)

    harness.edit(session, "Second")
    harness.tick(120.0)
    second = harness.recovery.observe().candidates[0]
    harness.save(tab_id, session_id)

    identifiers = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert identifiers[first.candidate_id] is RecoveryCandidateState.SUPERSEDED
    assert identifiers[second.candidate_id] is RecoveryCandidateState.SUPERSEDED

    report = harness.recovery.cleanup_automatic()

    assert report.deleted_count == 1
    survivors = {item.candidate_id for item in harness.recovery.observe().candidates}
    assert survivors == {second.candidate_id}


def test_only_the_newest_abandoned_copy_of_a_source_is_retained(
    harness: _Harness,
) -> None:
    _tab_id, session_id, session = harness.new_project()
    harness.edit(session, "First")
    harness.tick(120.0)
    harness.edit(session, "Second")
    harness.tick(300.0)
    before = {item.candidate_id: item.snapshot_time for item in (
        harness.recovery.observe().candidates
    )}
    assert len(before) == 2

    # The user closes the dirty tab and explicitly chooses to keep a copy.
    harness.recovery._unregister_session(session_id, discarded=True)
    abandoned = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert set(abandoned.values()) == {RecoveryCandidateState.ABANDONED}

    report = harness.recovery.cleanup_automatic()

    assert report.deleted_count == 1
    survivors = {
        item.candidate_id for item in harness.recovery.observe().candidates
    }
    assert survivors == {max(before, key=lambda key: before[key])}


def test_uncovered_edits_are_never_released_by_lifecycle_retention(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project()
    harness.edit(session, "Older edit")
    harness.tick(120.0)
    older = harness.recovery.observe().candidates[0]
    harness.edit(session, "Newer edit")
    harness.tick(300.0)
    newer = harness.recovery.observe().candidates[0]
    # The Save covers exactly the candidate whose content becomes the baseline;
    # the older copy stays unresolved.
    harness.save(tab_id, session_id)

    states = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert states[newer.candidate_id] is RecoveryCandidateState.SUPERSEDED
    assert states[older.candidate_id] is RecoveryCandidateState.USABLE

    harness.clocks.advance_wall(8.0 * _DAY)
    harness.recovery.refresh()
    report = harness.recovery.cleanup_automatic()

    survivors = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert report.deleted_count == 1
    assert newer.candidate_id not in survivors
    assert survivors == {older.candidate_id: RecoveryCandidateState.USABLE}
    assert harness.recovery.load_candidate(older.candidate_id).project.name == (
        "Retention"
    )


def test_failed_save_neither_covers_nor_releases_a_candidate(
    harness: _Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tab_id, session_id, session = harness.new_project()
    harness.edit(session)
    harness.tick(120.0)
    candidate = harness.recovery.observe().candidates[0]

    def _failing(request: object) -> object:
        raise ProjectStorageError(
            ProjectStorageErrorCode.DISK_FULL,
            "no space",
            ProjectStoragePhase.WRITE,
            getattr(request, "operation_id", "save-operation"),
        )

    monkeypatch.setattr(harness.workspace._storage, "prepare_publication", _failing)
    rejected = harness.save(tab_id, session_id)
    assert rejected.status.value != "committed"

    state, _issue = _state(harness)
    assert state is RecoveryCandidateState.USABLE

    # A failed Save never starts a life-cycle window, so time alone cannot
    # release the still unresolved copy.
    harness.clocks.advance_wall(8.0 * _DAY)
    harness.recovery.refresh()
    assert harness.recovery.cleanup_automatic().deleted_count == 0
    assert harness.recovery.observe().candidates[0].candidate_id == (
        candidate.candidate_id
    )


def test_late_write_interleaved_with_close_never_revives_or_releases(
    harness: _Harness,
) -> None:
    _tab_id, session_id, session = harness.new_project()
    harness.edit(session)
    harness.tick(120.0)
    retained = harness.recovery.observe().candidates[0]

    # A best-effort attempt is submitted, then the tab closes with Discard
    # before the writer settles: the late result must not become a claim.
    harness.edit(session, "Late edit")
    harness.clocks.advance(60.0)
    harness.recovery.note_application_inactive()
    harness.recovery._unregister_session(session_id, discarded=True)
    assert harness.recovery.flush(10.0)
    harness.recovery.tick()

    assert harness.recovery.observe().protections == ()
    states = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert states[retained.candidate_id] is RecoveryCandidateState.ABANDONED
    assert harness.recovery.cleanup_automatic().deleted_count == 0
    assert retained.candidate_id in {
        item.candidate_id for item in harness.recovery.observe().candidates
    }


def test_source_identity_uses_the_document_origin_not_only_the_core_id(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project("Identity")
    harness.edit(session)
    harness.tick(120.0)
    candidate = harness.recovery.observe().candidates[0]
    source = candidate.source
    assert source is not None
    assert source.project_id == candidate.project_id
    assert source.origin_path == harness.tmp_path / "Identity.movix"
    assert source.origin_kind is DocumentSourceKind.CANONICAL
    del tab_id, session_id


# -- availability vs. life-cycle during automatic cleanup -----------------
#
# `RDI-REQ-018` forbids silently deleting the last usable candidate of an
# unresolved source. Availability and life-cycle are different facts: a newer
# directory that is provably unusable (or only provisionally complete) must
# never be the reason the last *provably recoverable* copy loses protection.


def _newest_pair(
    harness: _Harness,
) -> tuple[object, object]:
    """Publish two candidates of one chain and return (older, newer)."""
    _tab_id, session_id, session = harness.new_project("Surface")
    harness.edit(session, "First")
    harness.tick(120.0)
    older = harness.recovery.observe().candidates[0]
    harness.edit(session, "Second")
    harness.tick(300.0)
    candidates = harness.recovery.observe().candidates
    assert len(candidates) == 2
    newer = next(
        item for item in candidates if item.candidate_id != older.candidate_id
    )
    assert newer.snapshot_time > older.snapshot_time
    del session_id
    return older, newer


def _payload_path(harness: _Harness, candidate_id: str) -> Path:
    return (
        harness.recovery._store.candidates_root
        / candidate_id
        / "project.movix.json"
    )


def _break_payload(harness: _Harness, candidate_id: str) -> None:
    """Remove one candidate payload: the directory is provably unusable."""
    _payload_path(harness, candidate_id).unlink()


def _survivors(harness: _Harness) -> set[str]:
    return {item.candidate_id for item in harness.recovery.observe().candidates}


def test_newer_corrupt_copy_never_displaces_the_last_usable_copy(
    harness: _Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    older, newer = _newest_pair(harness)
    _break_payload(harness, newer.candidate_id)
    harness.recovery.refresh()
    states = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert states[newer.candidate_id] is RecoveryCandidateState.CORRUPT
    assert states[older.candidate_id] is RecoveryCandidateState.USABLE

    # No safe free space left: the cleanup pass must release the unusable copy
    # and keep the last provably usable one.
    monkeypatch.setattr(
        harness.recovery._store,
        "free_space",
        lambda: (1, 10 * 1024**3),
    )
    report = harness.recovery.cleanup_automatic()

    assert report.deleted_count == 1
    assert newer.candidate_id not in _survivors(harness)
    assert older.candidate_id in _survivors(harness)
    content = harness.recovery.load_candidate(older.candidate_id)
    assert content.project.name == "Surface"


def test_newer_missing_payload_never_displaces_the_last_usable_copy_under_quota(
    tmp_path: Path,
) -> None:
    harness = _Harness(tmp_path)
    recovery = None
    try:
        older, newer = _newest_pair(harness)
        _break_payload(harness, newer.candidate_id)
        harness.close()

        # A one-candidate chain quota now forces exactly one release.
        recovery = ProjectRecoveryOwner(
            root=harness.tmp_path / "recovery",
            policy=ProjectRecoveryPolicy(max_candidates_per_project=1),
            _monotonic=harness.clocks.mono,
            _wall_clock=harness.clocks.wall_clock,
        )
        recovery.refresh()
        report = recovery.cleanup_automatic()

        assert report.deleted_count == 1
        survivors = {
            item.candidate_id for item in recovery.observe().candidates
        }
        assert newer.candidate_id not in survivors
        assert survivors == {older.candidate_id}
        # The surviving payload is actually recoverable, not just a manifest.
        assert recovery.load_candidate(older.candidate_id).project.name == (
            "Surface"
        )
    finally:
        if recovery is not None:
            recovery.close()
        harness.close()


def test_repeated_scans_and_cleanup_never_release_the_last_usable_copy(
    harness: _Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    older, newer = _newest_pair(harness)
    _break_payload(harness, newer.candidate_id)
    monkeypatch.setattr(
        harness.recovery._store,
        "free_space",
        lambda: (1, 10 * 1024**3),
    )

    for attempt in range(4):
        harness.recovery.refresh()
        harness.recovery.cleanup_automatic()
        assert older.candidate_id in _survivors(harness), attempt
        assert harness.recovery.load_candidate(older.candidate_id), attempt
        assert newer.candidate_id not in _survivors(harness), attempt


def test_deferred_verification_copy_never_displaces_the_last_usable_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A scan budget that defers the newer copy must not cost the older one."""
    harness = _Harness(tmp_path)
    recovery = None
    try:
        _tab_id, _session_id, session = harness.new_project("Deferred")
        harness.edit(session, "First")
        harness.tick(120.0)
        older = harness.recovery.observe().candidates[0]
        # Inflate the newer snapshot so a scan budget can verify the older copy
        # and still defer the newer one, whatever order the directory is read.
        for index in range(3):
            harness.structural_edit(session, f"Track {index}")
        harness.tick(300.0)
        candidates = harness.recovery.observe().candidates
        assert len(candidates) == 2
        newer = next(
            item for item in candidates if item.candidate_id != older.candidate_id
        )
        assert newer.byte_count > older.byte_count + 1

        harness.close()
        recovery = ProjectRecoveryOwner(
            root=harness.tmp_path / "recovery",
            policy=ProjectRecoveryPolicy(
                max_scan_verification_bytes=older.byte_count + 1,
            ),
            _monotonic=harness.clocks.mono,
            _wall_clock=harness.clocks.wall_clock,
        )
        recovery.refresh()
        states = {
            item.candidate_id: item for item in recovery.observe().candidates
        }
        assert states[older.candidate_id].state is RecoveryCandidateState.USABLE
        assert states[newer.candidate_id].state is RecoveryCandidateState.PENDING
        assert (
            states[newer.candidate_id].issue
            is RecoveryIssueCode.VERIFY_IN_PROGRESS
        )

        monkeypatch.setattr(
            recovery._store,
            "free_space",
            lambda: (1, 10 * 1024**3),
        )
        report = recovery.cleanup_automatic()

        # Both are protected independently: nothing is released, and the
        # provably usable copy is still the recoverable one.
        assert report.deleted_count == 0
        survivors = {
            item.candidate_id for item in recovery.observe().candidates
        }
        assert {older.candidate_id, newer.candidate_id} <= survivors
        assert (
            recovery.load_candidate(older.candidate_id).project.name == "Deferred"
        )
    finally:
        if recovery is not None:
            recovery.close()
        harness.close()


def test_retained_safety_copy_is_the_newest_available_not_the_newest_broken(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project("Safety")
    harness.edit(session, "First")
    harness.tick(120.0)
    first = harness.recovery.observe().candidates[0]
    harness.save(tab_id, session_id)
    harness.edit(session, "Second")
    harness.tick(120.0)
    second = harness.recovery.observe().candidates[0]
    harness.save(tab_id, session_id)
    states = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert states[first.candidate_id] is RecoveryCandidateState.SUPERSEDED
    assert states[second.candidate_id] is RecoveryCandidateState.SUPERSEDED

    # The newest covered copy loses its payload: it cannot be the retained
    # seven-day safety copy of this chain any more.
    _break_payload(harness, second.candidate_id)
    harness.recovery.refresh()

    report = harness.recovery.cleanup_automatic()

    assert report.deleted_count == 1
    assert second.candidate_id not in _survivors(harness)
    assert first.candidate_id in _survivors(harness)
    assert (
        harness.recovery.load_candidate(first.candidate_id).project.name
        == "Safety"
    )


def test_abandoned_copy_retention_follows_availability_too(
    harness: _Harness,
) -> None:
    _tab_id, session_id, session = harness.new_project("Abandoned")
    harness.edit(session, "First")
    harness.tick(120.0)
    first = harness.recovery.observe().candidates[0]
    harness.edit(session, "Second")
    harness.tick(300.0)
    candidates = harness.recovery.observe().candidates
    second = next(
        item for item in candidates if item.candidate_id != first.candidate_id
    )
    harness.recovery._unregister_session(session_id, discarded=True)
    assert {
        item.state for item in harness.recovery.observe().candidates
    } == {RecoveryCandidateState.ABANDONED}

    _break_payload(harness, second.candidate_id)
    harness.recovery.refresh()
    report = harness.recovery.cleanup_automatic()

    assert report.deleted_count == 1
    assert second.candidate_id not in _survivors(harness)
    assert first.candidate_id in _survivors(harness)
    assert (
        harness.recovery.load_candidate(first.candidate_id).project.name
        == "Abandoned"
    )
