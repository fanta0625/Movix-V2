"""Regressions for the recovery source identity.

A candidate belongs to one *source chain*: the Core ``project_id`` plus the kind
and absolute path of the document that lineage started from. The same Core id
can appear at two paths (a file copy), and the original Project and a recovered
branch can share both id and path, so neither grouping, Save coverage, Discard
marking nor cleanup may be scoped by the Core id alone -- and neither by the
bare path, which would break Save As continuity.
"""

from __future__ import annotations

import shutil
import threading
import time
from fractions import Fraction
from pathlib import Path
from typing import Iterator

import pytest

from movix.app import (
    DocumentSourceKind,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    ProjectRecoveryOwner,
    RecoveryCandidateState,
    RestoreRecoveredProjectRequest,
    SaveWorkspaceProjectAsRequest,
    SaveWorkspaceProjectRequest,
    Workspace,
)
from movix.app.project_storage import _StandardLibraryPreparedProjectStorage
from movix.core import FrameRate, ProgramCanvas, ProgramSettings
from movix.editing import ProjectEditRequest, ReplaceProgramSettingsEdit


class _Clocks:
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


class _Harness:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.clocks = _Clocks()
        self.recovery = ProjectRecoveryOwner(
            root=tmp_path / "recovery",
            _monotonic=self.clocks.mono,
            _wall_clock=self.clocks.wall_clock,
        )
        self.workspace = Workspace(_project_recovery=self.recovery)

    def new_project(self, name: str) -> tuple[str, str, object]:
        target = self.tmp_path / f"{name}.movix"
        result = self.workspace.new_project(
            NewWorkspaceProjectRequest(
                project_name=name,
                sequence_name="Sequence",
                timeline_name="Timeline",
                target=target,
                replace_existing=False,
                program_settings=_settings(),
                expected_workspace_revision=(
                    self.workspace.observe().workspace_revision
                ),
            )
        )
        assert result.status.value == "committed"
        tab = next(
            item
            for item in self.workspace.observe().tabs
            if item.session_id == result.workspace_state.current_tab_id
            or item.tab_id == result.workspace_state.current_tab_id
        )
        return tab.tab_id, tab.session_id, self.session(tab.tab_id, tab.session_id)

    def open_project(self, path: Path) -> tuple[str, str, object]:
        result = self.workspace.open_project(
            OpenWorkspaceProjectRequest(
                path=path,
                expected_workspace_revision=(
                    self.workspace.observe().workspace_revision
                ),
            )
        )
        assert result.status.value == "committed", result
        tab_id = result.workspace_state.current_tab_id
        tab = next(
            item
            for item in self.workspace.observe().tabs
            if item.tab_id == tab_id
        )
        return tab.tab_id, tab.session_id, self.session(tab.tab_id, tab.session_id)

    def session(self, tab_id: str, session_id: str) -> object:
        return self.workspace.get_project_session(
            tab_id=tab_id,
            session_id=session_id,
        )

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

    def tick(self, seconds: float = 0.0) -> None:
        self.clocks.advance(seconds)
        self.recovery.tick()
        assert self.recovery.flush(10.0)
        self.recovery.tick()

    def advance(self, seconds: float) -> None:
        """Move the injected clock without settling the writer."""
        self.clocks.advance(seconds)

    def tick_only(self) -> None:
        """One owner tick; the caller decides when the writer settles."""
        self.recovery.tick()

    def protection_for(self, tab_id: str) -> object:
        return next(
            item
            for item in self.recovery.observe().protections
            if item.tab_id == tab_id
        )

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

    def save_as(self, tab_id: str, session_id: str, target: Path) -> object:
        tab = next(
            item
            for item in self.workspace.observe().tabs
            if item.tab_id == tab_id
        )
        result = self.workspace.save_project_as(
            SaveWorkspaceProjectAsRequest(
                tab.tab_id,
                tab.session_id,
                target,
                False,
                tab.tab_revision,
                tab.session_revision,
                tab.project_revision,
            )
        )
        self.recovery.tick()
        return result

    def copy_closed_project(self, source: Path, target: Path) -> None:
        """Copy one saved Project file so both files carry the same Core id."""
        shutil.copy2(source, target)

    def recover_first_candidate(self) -> tuple[str, str, object]:
        candidate = self.recovery.observe().candidates[0]
        return self.restore_candidate(candidate.candidate_id)

    def restore_candidate(
        self,
        candidate_id: str,
    ) -> tuple[str, str, object]:
        """Open one candidate as a new recovered branch through the real path."""
        content = self.recovery.load_candidate(candidate_id)
        result = self.workspace.restore_recovered_project(
            RestoreRecoveredProjectRequest(
                candidate_id=candidate_id,
                project=content.project,
                source_path=content.candidate.source_path,
                source_schema=content.candidate.source_schema,
                display_name=content.candidate.display_name,
                snapshot_time=content.candidate.snapshot_time,
                expected_workspace_revision=(
                    self.workspace.observe().workspace_revision
                ),
            )
        )
        assert result.status.value == "committed", result
        recovered_id = result.workspace_state.current_tab_id
        tab = next(
            item
            for item in self.workspace.observe().tabs
            if item.tab_id == recovered_id
        )
        self.recovery.tick()
        return tab.tab_id, tab.session_id, self.session(tab.tab_id, tab.session_id)

    def close(self) -> None:
        self.recovery.close(timeout=5.0)


@pytest.fixture()
def harness(tmp_path: Path) -> Iterator[_Harness]:
    instance = _Harness(tmp_path)
    yield instance
    instance.close()


def _states(harness: _Harness) -> dict[str, RecoveryCandidateState]:
    return {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }


def _two_paths_with_one_core_id(harness: _Harness) -> tuple[object, object]:
    """Create one Project, copy its file, and open both as ordinary tabs."""
    tab_id, session_id, session = harness.new_project("Copied")
    original = harness.tmp_path / "Copied.movix"
    harness.copy_closed_project(original, harness.tmp_path / "Copied Backup.movix")
    other_tab_id, other_session_id, other_session = harness.open_project(
        harness.tmp_path / "Copied Backup.movix"
    )
    harness.edit(session, "Original edit")
    harness.edit(other_session, "Copy edit")
    harness.tick(120.0)
    del tab_id, session_id, other_tab_id, other_session_id
    return session, other_session


def test_same_core_id_at_two_paths_is_two_source_chains(
    harness: _Harness,
) -> None:
    _two_paths_with_one_core_id(harness)

    state = harness.recovery.observe()
    candidates = state.candidates
    assert len(candidates) == 2
    assert candidates[0].project_id == candidates[1].project_id
    assert candidates[0].source != candidates[1].source
    assert len(state.groups) == 2
    assert {group.source.origin_path.name for group in state.groups} == {
        "Copied.movix",
        "Copied Backup.movix",
    }
    assert all(group.source is not None for group in state.groups)


def test_cleanup_of_one_source_never_deletes_the_same_id_copy(
    harness: _Harness,
) -> None:
    _two_paths_with_one_core_id(harness)
    before = harness.recovery.observe().candidates
    original = next(
        item for item in before if item.source.origin_path.name == "Copied.movix"
    )
    backup = next(
        item
        for item in before
        if item.source.origin_path.name == "Copied Backup.movix"
    )

    report = harness.recovery.cleanup_source(original.source)

    assert report.deleted_count == 1
    remaining = {item.candidate_id for item in harness.recovery.observe().candidates}
    assert remaining == {backup.candidate_id}
    assert harness.recovery.observe().groups[0].source == backup.source


def test_saving_one_source_never_covers_the_identical_copy(
    harness: _Harness,
) -> None:
    # Both files start with identical Project content, so a content-digest match
    # alone would wrongly attribute the cover to the other chain.
    tab_id, session_id, session = harness.new_project("Identical")
    harness.edit(session, "Edit")
    harness.tick(120.0)
    candidate = harness.recovery.observe().candidates[0]
    harness.copy_closed_project(
        harness.tmp_path / "Identical.movix",
        harness.tmp_path / "Identical Copy.movix",
    )
    copy_tab_id, copy_session_id, copy_session = harness.open_project(
        harness.tmp_path / "Identical Copy.movix"
    )
    harness.edit(copy_session, "Copy edit")
    harness.tick(120.0)
    copy_candidate = next(
        item
        for item in harness.recovery.observe().candidates
        if item.candidate_id != candidate.candidate_id
    )

    saved = harness.save(copy_tab_id, copy_session_id)
    assert saved.status.value == "committed"

    states = _states(harness)
    assert states[copy_candidate.candidate_id] is RecoveryCandidateState.SUPERSEDED
    assert states[candidate.candidate_id] is RecoveryCandidateState.USABLE


def test_original_and_recovered_branch_are_distinct_sources(
    harness: _Harness,
) -> None:
    _tab_id, _session_id, session = harness.new_project("Branch")
    harness.edit(session)
    harness.tick(120.0)
    canonical = harness.recovery.observe().candidates[0]

    recovered_tab_id, recovered_session_id, recovered = (
        harness.recover_first_candidate()
    )
    harness.edit(recovered, "Recovered edit")
    harness.tick(120.0)

    candidates = harness.recovery.observe().candidates
    assert len(candidates) == 2
    assert {item.project_id for item in candidates} == {canonical.project_id}
    branch = next(
        item for item in candidates if item.project_id == canonical.project_id
        and item.candidate_id != canonical.candidate_id
    )
    assert branch.source != canonical.source
    assert branch.source.origin_kind is DocumentSourceKind.RECOVERED
    assert canonical.source.origin_kind is DocumentSourceKind.CANONICAL
    # Same absolute path, different source kind: still two chains.
    assert branch.source.origin_path == canonical.source.origin_path
    assert len(harness.recovery.observe().groups) == 2

    # Keeping the branch's copies on Discard must not mark the original chain.
    harness.recovery._unregister_session(recovered_session_id, discarded=True)
    states = _states(harness)
    assert states[branch.candidate_id] is RecoveryCandidateState.ABANDONED
    assert states[canonical.candidate_id] is RecoveryCandidateState.USABLE

    report = harness.recovery.cleanup_source(canonical.source)
    assert report.deleted_count == 1
    assert {
        item.candidate_id for item in harness.recovery.observe().candidates
    } == {branch.candidate_id}
    del recovered_tab_id


def test_save_as_keeps_one_source_chain_with_the_new_path(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project("Moved")
    harness.edit(session)
    harness.tick(120.0)
    first = harness.recovery.observe().candidates[0]

    target = harness.tmp_path / "Moved Elsewhere.movix"
    saved = harness.save_as(tab_id, session_id, target)
    assert saved.status.value == "committed", saved

    harness.edit(session, "After move")
    harness.tick(120.0)
    candidates = harness.recovery.observe().candidates
    assert len(candidates) == 2
    second = next(
        item for item in candidates if item.candidate_id != first.candidate_id
    )
    # One chain: the origin stays the original document, the current path moved.
    assert second.source == first.source
    assert second.source_path == target
    assert first.source_path == harness.tmp_path / "Moved.movix"
    assert len(harness.recovery.observe().groups) == 1

    report = harness.recovery.cleanup_source(first.source)
    assert report.deleted_count == 2
    assert harness.recovery.observe().candidates == ()


def test_deleting_one_source_chain_leaves_other_sources_unchanged(
    harness: _Harness,
) -> None:
    first_tab, first_session_id, first = harness.new_project("First")
    second_tab, second_session_id, second = harness.new_project("Second")
    harness.edit(first, "First edit")
    harness.edit(second, "Second edit")
    harness.tick(120.0)
    first_candidate = next(
        item
        for item in harness.recovery.observe().candidates
        if item.display_name == "First"
    )
    second_candidate = next(
        item
        for item in harness.recovery.observe().candidates
        if item.display_name == "Second"
    )

    report = harness.recovery.cleanup_source(first_candidate.source)

    assert report.deleted_count == 1
    remaining = harness.recovery.observe().candidates
    assert [item.candidate_id for item in remaining] == [
        second_candidate.candidate_id
    ]
    assert remaining[0].state is RecoveryCandidateState.USABLE
    del first_tab, second_tab, first_session_id, second_session_id


def test_source_identity_is_not_a_path_prefix_scope(harness: _Harness) -> None:
    tab_id, session_id, session = harness.new_project("Prefix")
    harness.edit(session)
    harness.tick(120.0)
    project_path = harness.tmp_path / "Prefix.movix"
    sibling = harness.tmp_path / "Prefix.movix.bak"
    harness.copy_closed_project(project_path, sibling)
    _sibling_tab, _sibling_session_id, sibling_session = harness.open_project(
        sibling
    )
    harness.edit(sibling_session, "Sibling edit")
    harness.tick(120.0)
    original = next(
        item
        for item in harness.recovery.observe().candidates
        if item.source_path == project_path
    )
    kept = next(
        item
        for item in harness.recovery.observe().candidates
        if item.source_path == sibling
    )

    harness.recovery.cleanup_source(original.source)

    assert {
        item.candidate_id for item in harness.recovery.observe().candidates
    } == {kept.candidate_id}
    del tab_id, session_id


# -- independent recovery branches ---------------------------------------
#
# Two restored branches of one document share `project_id`, origin path and
# source kind, so a derived document identity alone cannot tell them apart.
# Each branch is its own durable lineage: Save coverage, Discard marking and
# cleanup of one branch must never reach the other (`RDI-REQ-018`,
# `RDI-REQ-027`, `RDI-SC-008`).


def _seed_candidate(harness: _Harness, name: str) -> object:
    _tab_id, _session_id, session = harness.new_project(name)
    harness.edit(session, f"{name} edit")
    harness.tick(120.0)
    return harness.recovery.observe().candidates[0]


def _branch_candidate(harness: _Harness, known: set[str]) -> object:
    candidates = [
        item
        for item in harness.recovery.observe().candidates
        if item.candidate_id not in known
    ]
    assert len(candidates) == 1, candidates
    return candidates[0]


def test_two_restore_branches_of_one_candidate_are_separate_sources(
    harness: _Harness,
) -> None:
    canonical = _seed_candidate(harness, "Twin")
    seen = {canonical.candidate_id}

    first_tab, _first_session_id, first_session = harness.restore_candidate(
        canonical.candidate_id
    )
    harness.edit(first_session, "Branch one edit")
    harness.tick(120.0)
    branch_one = _branch_candidate(harness, seen)
    seen.add(branch_one.candidate_id)

    second_tab, second_session_id, second_session = harness.restore_candidate(
        canonical.candidate_id
    )
    harness.edit(second_session, "Branch two edit")
    harness.tick(120.0)
    branch_two = _branch_candidate(harness, seen)

    # Identical Core id, identical source path and kind, different lineage.
    assert branch_one.project_id == branch_two.project_id
    assert branch_one.source_path == branch_two.source_path
    assert branch_one.source_kind is branch_two.source_kind
    assert branch_one.source != branch_two.source

    sources = [group.source for group in harness.recovery.observe().groups]
    assert branch_one.source in sources
    assert branch_two.source in sources
    assert len(harness.recovery.observe().groups) == 3

    report = harness.recovery.cleanup_source(branch_one.source)

    assert report.deleted_count == 1
    survivors = {
        item.candidate_id for item in harness.recovery.observe().candidates
    }
    assert branch_two.candidate_id in survivors
    assert canonical.candidate_id in survivors
    assert harness.recovery.load_candidate(branch_two.candidate_id)

    # Retaining the closed branch marks only that branch.
    harness.recovery._unregister_session(second_session_id, discarded=True)
    states = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert states[branch_two.candidate_id] is RecoveryCandidateState.ABANDONED
    assert states[canonical.candidate_id] is RecoveryCandidateState.USABLE
    del first_tab, second_tab, _first_session_id


def test_save_as_of_one_branch_never_covers_the_other_branch(
    harness: _Harness,
) -> None:
    canonical = _seed_candidate(harness, "Covers")
    seen = {canonical.candidate_id}
    first_tab, first_session_id, first_session = harness.restore_candidate(
        canonical.candidate_id
    )
    _second_tab, _second_session_id, second_session = harness.restore_candidate(
        canonical.candidate_id
    )
    # Both branches carry the same Project content, so only the lineage can
    # decide which copies a successful Save is allowed to cover.
    harness.edit(first_session, "Branch edit")
    harness.edit(second_session, "Branch edit")
    harness.tick(120.0)
    published = [
        item
        for item in harness.recovery.observe().candidates
        if item.candidate_id not in seen
    ]
    assert len(published) == 2
    assert published[0].source != published[1].source
    assert published[0].content_sha256 == published[1].content_sha256
    branch_one_id = next(
        item.last_success_candidate_id
        for item in harness.recovery.observe().protections
        if item.tab_id == first_tab
    )
    assert branch_one_id is not None
    other_id = next(
        item.candidate_id
        for item in published
        if item.candidate_id != branch_one_id
    )

    target = harness.tmp_path / "Covers Branch.movix"
    saved = harness.save_as(first_tab, first_session_id, target)
    assert saved.status.value == "committed", saved

    states = {
        item.candidate_id: item.state
        for item in harness.recovery.observe().candidates
    }
    assert states[branch_one_id] is RecoveryCandidateState.SUPERSEDED
    assert states[other_id] is RecoveryCandidateState.USABLE


def test_reopening_the_original_path_after_save_as_is_a_different_source(
    harness: _Harness,
) -> None:
    tab_id, session_id, session = harness.new_project("Moved Doc")
    harness.edit(session, "Before move")
    harness.tick(120.0)
    before_move = harness.recovery.observe().candidates[0]

    target = harness.tmp_path / "Moved Doc Elsewhere.movix"
    saved = harness.save_as(tab_id, session_id, target)
    assert saved.status.value == "committed", saved
    harness.edit(session, "After move")
    harness.tick(120.0)
    after_move = _branch_candidate(harness, {before_move.candidate_id})

    # The lineage that started here owns the original document identity; a new
    # tab opening the same original path is a different source.
    reopened_tab, _reopened_session_id, reopened_session = harness.open_project(
        harness.tmp_path / "Moved Doc.movix"
    )
    harness.edit(reopened_session, "Reopened edit")
    harness.tick(120.0)
    reopened = _branch_candidate(
        harness, {before_move.candidate_id, after_move.candidate_id}
    )

    assert reopened.source != after_move.source
    assert len(harness.recovery.observe().groups) == 2

    harness.recovery.cleanup_source(reopened.source)

    survivors = {
        item.candidate_id for item in harness.recovery.observe().candidates
    }
    assert after_move.candidate_id in survivors
    assert before_move.candidate_id in survivors
    assert harness.recovery.load_candidate(after_move.candidate_id)
    del tab_id, reopened_tab


# -- the Save As window before the new path has any candidate -------------
#
# Isolation must not depend on the next snapshot having completed: right after
# Save As the moved tab already lives at the new path, but no candidate for that
# path exists yet. Reopening the old path in that window is still a different
# source (`RDI-REQ-018`, `RDI-REQ-027`, `RDI-SC-008`).


def _published_paths(harness: _Harness) -> set[Path]:
    """Source paths of the candidates that are actually published."""
    return {
        item.source_path
        for item in harness.recovery.observe().candidates
        if item.source_path is not None
    }


def _move_without_copy(
    harness: _Harness,
    name: str,
) -> tuple[str, str, object, object, Path]:
    """Seed one candidate, Save As to a new path, and publish nothing there."""
    tab_id, session_id, session = harness.new_project(name)
    harness.edit(session, "Before move")
    harness.tick(120.0)
    before_move = harness.recovery.observe().candidates[0]
    target = harness.tmp_path / f"{name} Elsewhere.movix"
    saved = harness.save_as(tab_id, session_id, target)
    assert saved.status.value == "committed", saved
    assert _published_paths(harness) == {harness.tmp_path / f"{name}.movix"}
    return tab_id, session_id, session, before_move, target


def test_reopening_the_old_path_before_the_new_path_has_a_copy(
    harness: _Harness,
) -> None:
    tab_id, session_id, session, before_move, target = _move_without_copy(
        harness, "Window"
    )

    reopened_tab, _reopened_session_id, reopened_session = harness.open_project(
        harness.tmp_path / "Window.movix"
    )
    harness.edit(session, "Moved document edit")
    harness.edit(reopened_session, "Reopened edit")
    harness.tick(120.0)

    published = [
        item
        for item in harness.recovery.observe().candidates
        if item.candidate_id != before_move.candidate_id
    ]
    assert len(published) == 2
    moved_copy = next(item for item in published if item.source_path == target)
    reopened_copy = next(item for item in published if item.source_path != target)

    # Save As continuity for the moved tab, isolation for the reopened one.
    assert moved_copy.source == before_move.source
    assert reopened_copy.source != before_move.source
    assert len({item.source for item in harness.recovery.observe().candidates}) == 2

    # Both live tabs keep distinct claims while the user works in them.
    assert (
        harness.protection_for(tab_id).source
        != harness.protection_for(reopened_tab).source
    )

    report = harness.recovery.cleanup_source(reopened_copy.source)

    assert report.deleted_count == 1
    survivors = {
        item.candidate_id for item in harness.recovery.observe().candidates
    }
    assert reopened_copy.candidate_id not in survivors
    assert moved_copy.candidate_id in survivors
    assert before_move.candidate_id in survivors
    assert harness.recovery.load_candidate(moved_copy.candidate_id)
    del session_id


def test_reopening_the_old_path_while_the_new_path_copy_is_still_writing(
    harness: _Harness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = _DelayedStorage()
    tab_id, session_id, session = harness.new_project("In Flight")
    harness.edit(session, "Before move")
    harness.tick(120.0)
    before_move = harness.recovery.observe().candidates[0]

    # From here on the recovery writer blocks inside its job, so the new path
    # never gets a published candidate during the window under test.
    monkeypatch.setattr(harness.recovery._store, "_storage", storage)
    target = harness.tmp_path / "In Flight Elsewhere.movix"
    assert harness.save_as(tab_id, session_id, target).status.value == "committed"

    harness.edit(session, "Moved document edit")
    harness.advance(120.0)
    harness.tick_only()
    assert storage.entered.wait(10.0)
    assert _published_paths(harness) == {harness.tmp_path / "In Flight.movix"}

    reopened_tab, _reopened_session_id, reopened_session = harness.open_project(
        harness.tmp_path / "In Flight.movix"
    )
    harness.edit(reopened_session, "Reopened edit")
    # The reopened tab reaches its own first-copy boundary, so its identity is
    # frozen while the moved tab's new-path write is still unpublished. Its own
    # job only queues behind that one.
    harness.advance(120.0)
    harness.tick_only()

    # The reopened tab is isolated while the moved tab's copy is still writing.
    moved_source = harness.protection_for(tab_id).source
    reopened_source = harness.protection_for(reopened_tab).source
    assert reopened_source != moved_source
    assert reopened_source.lineage is not None
    assert moved_source.lineage is None
    assert _published_paths(harness) == {harness.tmp_path / "In Flight.movix"}

    storage.gate.set()
    assert harness.recovery.flush(20.0)
    harness.tick(120.0)

    published = [
        item
        for item in harness.recovery.observe().candidates
        if item.candidate_id != before_move.candidate_id
    ]
    assert len(published) == 2
    moved_copy = next(item for item in published if item.source_path == target)
    reopened_copy = next(item for item in published if item.source_path != target)
    assert moved_copy.source == moved_source == before_move.source
    assert reopened_copy.source == reopened_source

    harness.recovery.cleanup_source(reopened_copy.source)

    survivors = {
        item.candidate_id for item in harness.recovery.observe().candidates
    }
    assert moved_copy.candidate_id in survivors
    assert harness.recovery.load_candidate(moved_copy.candidate_id)
    assert reopened_copy.candidate_id not in survivors
    del session_id
