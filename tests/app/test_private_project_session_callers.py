from __future__ import annotations

import inspect
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import pytest

import movix.app as app
import movix.app._project_session_caller as caller
import movix.core as core
import movix.editing as editing
import movix.app.project_session as session_module
from movix.app.project_storage import (
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
)
from movix.core import FrameRate, Time, TimeRange, TrackKind
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._target_project import _TargetProject
from movix.editing._project_history import PreparedProjectCommit
from movix.editing.project_edits import (
    MoveClipEdit,
    ProjectEditRequest,
    ReplaceProgramSettingsEdit,
)
from movix.editing.project_result import (
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
)


def _settings(*, width: int = 1_920) -> ProgramSettings:
    return ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(width, 1_080, Fraction(1, 1)),
    )


def _project(*, suffix: str) -> _TargetProject:
    project = _TargetProject.create(
        name=f"Project {suffix}",
        sequence_name=f"Sequence {suffix}",
        timeline_name=f"Timeline {suffix}",
        program_settings=_settings(),
        project_id=f"project-{suffix}",
        sequence_id=f"sequence-{suffix}",
        timeline_id=f"timeline-{suffix}",
    )
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(
        track_id=f"track-{suffix}",
        name="Titles",
        kind=TrackKind.SUBTITLE,
    )
    for index, start in enumerate((0, 3, 6, 9), start=1):
        editor.insert_text_clip(
            track_id=track.id,
            text=f"Title {index}",
            timeline_range=TimeRange(Time.seconds(start), Time.seconds(2)),
            clip_id=f"clip-{suffix}-{index}",
            name=f"Title {index}",
        )
    return project


@dataclass(frozen=True, slots=True)
class _Harness:
    bundle: caller._PrivateSessionRuntimeBundle
    storage: caller._PrivateInMemoryProjectStorage


def _harness(
    *,
    suffix: str,
    rejections: tuple[ProjectStorageError, ...] = (),
) -> _Harness:
    project = _project(suffix=suffix)
    snapshot = create_project_semantic_snapshot(project)
    operation_id = f"stage-{suffix}"
    staged = session_module._stage_project_session(
        session_module._StageProjectSessionRequest(
            operation_id=operation_id,
            session_id=f"session-{suffix}",
            project=project,
            semantic_snapshot=snapshot,
            source_kind=session_module.DocumentSourceKind.CANONICAL,
            source_schema="movix.project.v0.3",
            path=Path(f"E:/projects/{suffix}.movix"),
            saved_baseline=snapshot,
        )
    )
    session = staged._consume_for_workspace_commit(
        operation_id=operation_id
    ).session
    storage = caller._PrivateInMemoryProjectStorage(rejections=rejections)
    timeline = caller._PrivateTimelineEditCoordinator(
        tab_id=f"tab-{suffix}",
        owner=session,
    )
    lifecycle = caller._PrivateProjectLifecycleAdapter(
        owner=session,
        storage=storage,
    )
    return _Harness(
        caller._PrivateSessionRuntimeBundle(
            tab_id=f"tab-{suffix}",
            session_id=f"session-{suffix}",
            project_session=session,
            timeline_editing=timeline,
            lifecycle=lifecycle,
        ),
        storage,
    )


def _callers(*harnesses: _Harness):
    composition = caller._PrivateCallerComposition(
        tuple(value.bundle for value in harnesses)
    )
    provider = caller._PrivateCommandContextProvider(composition=composition)
    router = caller._PrivateCallerRouter(provider=provider)
    return composition, provider, router


class _TestOnlyQtCallerAdapter:
    """Product-unreachable Qt-side handoff to the exact private caller router."""

    __slots__ = ("_router",)

    def __init__(self, *, router: caller._PrivateCallerRouter) -> None:
        if not isinstance(router, caller._PrivateCallerRouter):
            raise TypeError("router must be a _PrivateCallerRouter")
        self._router = router

    def dispatch(
        self,
        invocation: caller._PrivateCallerInvocation,
    ) -> caller._PrivateCallerResult:
        return self._router.dispatch(invocation)


def _dispatch_edit(
    router: caller._PrivateCallerRouter,
    bundle: caller._PrivateSessionRuntimeBundle,
    *,
    operations,
    name: str,
    transaction_id: str,
):
    return router.dispatch(
        caller._PrivateCallerInvocation(
            caller._PrivateCallerCommand.EXECUTE,
            bundle.tab_id,
            bundle.session_id,
            operations=operations,
            name=name,
            transaction_id=transaction_id,
        )
    )


def test_explicit_composition_resolves_only_exact_tab_and_session() -> None:
    first = _harness(suffix="a")
    second = _harness(suffix="b")
    composition, provider, _ = _callers(first, second)

    assert composition.get_bundle(
        tab_id="tab-a", session_id="session-a"
    ) is first.bundle
    assert provider.resolve(
        tab_id="tab-b", session_id="session-b"
    ).bundle is second.bundle
    with pytest.raises(caller._PrivateCallerTargetError) as unknown:
        composition.get_bundle(tab_id="tab-missing", session_id="session-a")
    assert unknown.value.code is caller._PrivateCallerTargetErrorCode.TAB_UNKNOWN
    with pytest.raises(caller._PrivateCallerTargetError) as stale:
        composition.get_bundle(tab_id="tab-a", session_id="session-b")
    assert stale.value.code is caller._PrivateCallerTargetErrorCode.SESSION_STALE

    assert first.bundle.timeline_editing.project_editing is first.bundle.project_session.editing
    assert first.bundle.project_session.editing is not second.bundle.project_session.editing
    assert not hasattr(composition, "current")


def test_qt_side_captured_a_call_stays_exact_after_current_switches_to_b() -> None:
    first = _harness(suffix="qt-a")
    second = _harness(suffix="qt-b")
    _, _, router = _callers(first, second)
    adapter = _TestOnlyQtCallerAdapter(router=router)
    simulated_current = first.bundle
    invocation = caller._PrivateCallerInvocation(
        caller._PrivateCallerCommand.EXECUTE,
        simulated_current.tab_id,
        simulated_current.session_id,
        operations=(ReplaceProgramSettingsEdit(_settings(width=1_280)),),
        name="Qt captured A settings",
        transaction_id="tx-qt-a",
    )
    first_before = first.bundle.project_session.observe()
    second_before = second.bundle.project_session.observe()

    simulated_current = second.bundle
    routed = adapter.dispatch(invocation)

    assert simulated_current is second.bundle
    assert routed.tab_id == first.bundle.tab_id
    assert routed.session_id == first.bundle.session_id
    assert isinstance(routed.owner_result, ProjectEditResult)
    assert routed.owner_result.status is ProjectEditStatus.COMMITTED
    assert routed.owner_result.transaction_id == "tx-qt-a"
    first_after = first.bundle.project_session.observe()
    second_after = second.bundle.project_session.observe()
    assert first_after.state.project_revision == first_before.state.project_revision + 1
    assert first_after.editing.history.cursor == first_before.editing.history.cursor + 1
    assert second_after.state == second_before.state
    assert second_after.semantic_snapshot == second_before.semantic_snapshot
    assert second_after.editing == second_before.editing


def test_qt_side_stale_a_correlation_is_typed_and_never_redirects_to_b() -> None:
    first = _harness(suffix="qt-stale-a")
    second = _harness(suffix="qt-stale-b")
    _, _, router = _callers(first, second)
    adapter = _TestOnlyQtCallerAdapter(router=router)
    stale_invocation = caller._PrivateCallerInvocation(
        caller._PrivateCallerCommand.EXECUTE,
        first.bundle.tab_id,
        "expired-session-qt-a",
        operations=(ReplaceProgramSettingsEdit(_settings(width=1_280)),),
        name="Qt stale A settings",
        transaction_id="tx-qt-stale-a",
    )
    first_before = first.bundle.project_session.observe()
    second_before = second.bundle.project_session.observe()
    simulated_current = second.bundle

    with pytest.raises(caller._PrivateCallerTargetError) as stale:
        adapter.dispatch(stale_invocation)

    assert simulated_current is second.bundle
    assert stale.value.code is caller._PrivateCallerTargetErrorCode.SESSION_STALE
    assert stale.value.tab_id == first.bundle.tab_id
    assert stale.value.session_id == "expired-session-qt-a"
    first_after = first.bundle.project_session.observe()
    second_after = second.bundle.project_session.observe()
    assert first_after.state == first_before.state
    assert first_after.semantic_snapshot == first_before.semantic_snapshot
    assert first_after.editing == first_before.editing
    assert second_after.state == second_before.state
    assert second_after.semantic_snapshot == second_before.semantic_snapshot
    assert second_after.editing == second_before.editing


def test_qt_side_preserves_lifecycle_result_operation_and_has_no_state_cache() -> None:
    harness = _harness(suffix="qt-lifecycle")
    _, _, router = _callers(harness)
    adapter = _TestOnlyQtCallerAdapter(router=router)
    harness.bundle.timeline_editing.replace_program_settings(
        program_settings=_settings(width=1_280),
        transaction_id="tx-qt-lifecycle-dirty",
    )

    routed = adapter.dispatch(
        caller._PrivateCallerInvocation(
            caller._PrivateCallerCommand.SAVE,
            harness.bundle.tab_id,
            harness.bundle.session_id,
            operation_id="save-qt-lifecycle",
        )
    )

    assert isinstance(routed.owner_result, session_module.ProjectSessionOperationResult)
    assert routed.owner_result.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert routed.owner_result.operation_id == "save-qt-lifecycle"
    assert routed.owner_result.session_id == harness.bundle.session_id
    assert adapter.__slots__ == ("_router",)
    assert not hasattr(adapter, "__dict__")
    for forbidden in (
        "project",
        "history",
        "baseline",
        "dirty",
        "revision",
        "observation",
        "current_tab",
        "current_session",
    ):
        assert not hasattr(adapter, forbidden)


def test_move_trim_delete_split_settings_undo_redo_share_one_facade() -> None:
    harness = _harness(suffix="chain")
    coordinator = harness.bundle.timeline_editing
    results = (
        coordinator.move(
            clip_id="clip-chain-1",
            new_start=Time.frames(15, FrameRate(30, 1)),
            transaction_id="tx-move",
        ),
        coordinator.trim_start(
            clip_id="clip-chain-2",
            new_start=Time.frames(105, FrameRate(30, 1)),
            transaction_id="tx-trim-start",
        ),
        coordinator.trim_end(
            clip_id="clip-chain-2",
            new_end=Time.frames(135, FrameRate(30, 1)),
            transaction_id="tx-trim-end",
        ),
        coordinator.delete(
            clip_id="clip-chain-3",
            transaction_id="tx-delete",
        ),
        coordinator.split(
            clip_id="clip-chain-4",
            at=Time.seconds(10),
            transaction_id="tx-split",
        ),
        coordinator.replace_program_settings(
            program_settings=_settings(width=1_280),
            transaction_id="tx-settings",
        ),
    )
    assert all(value.status is ProjectEditStatus.COMMITTED for value in results)
    assert tuple(value.transaction_id for value in results) == (
        "tx-move",
        "tx-trim-start",
        "tx-trim-end",
        "tx-delete",
        "tx-split",
        "tx-settings",
    )
    after = harness.bundle.project_session.observe()
    assert after.editing.history.cursor == after.editing.history.entry_count == 6
    assert after.state.project_revision == 6

    undone = coordinator.undo(observation=after)
    after_undo = harness.bundle.project_session.observe()
    redone = coordinator.redo(observation=after_undo)
    assert undone.status is redone.status is ProjectEditStatus.COMMITTED
    assert undone.transaction_id == redone.transaction_id == "tx-settings"
    assert harness.bundle.project_session.observe().editing.history.cursor == 6


def test_router_commits_graph_and_settings_as_one_correlated_transaction() -> None:
    harness = _harness(suffix="composite")
    _, _, router = _callers(harness)
    before = harness.bundle.project_session.observe()
    routed = _dispatch_edit(
        router,
        harness.bundle,
        operations=(
            MoveClipEdit("clip-composite-1", Time.seconds(1)),
            ReplaceProgramSettingsEdit(_settings(width=1_280)),
        ),
        name="Move and resize",
        transaction_id="tx-composite",
    )
    result = routed.owner_result
    assert result.status is ProjectEditStatus.COMMITTED
    assert result.transaction_id == "tx-composite"
    assert result.entry_id is not None
    after = harness.bundle.project_session.observe()
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.cursor == before.editing.history.cursor + 1
    assert after.editing.history.next_undo is not None
    assert after.editing.history.next_undo.transaction_id == "tx-composite"


def test_provider_projects_command_state_from_one_owner_observation(
    monkeypatch,
) -> None:
    harness = _harness(suffix="state")
    _, provider, _ = _callers(harness)
    calls = 0
    original = session_module.ProjectSession.observe

    def counted(self):
        nonlocal calls
        calls += 1
        return original(self)

    monkeypatch.setattr(session_module.ProjectSession, "observe", counted)
    context = provider.resolve(tab_id="tab-state", session_id="session-state")
    assert calls == 1
    assert context.command_state.project_revision == context.observation.state.project_revision
    assert context.command_state.session_revision == context.observation.state.session_revision
    assert context.command_state.can_undo == context.observation.editing.history.can_undo
    assert context.command_state.can_redo == context.observation.editing.history.can_redo

    context.bundle.timeline_editing.replace_program_settings(
        program_settings=_settings(width=1_280),
        transaction_id="tx-state",
    )
    calls = 0
    changed = provider.resolve(tab_id="tab-state", session_id="session-state")
    assert calls == 1
    assert changed.command_state.can_undo
    assert changed.command_state.project_revision == 1


def test_save_uses_memory_seam_preserves_history_and_stales_old_prepare() -> None:
    harness = _harness(suffix="save")
    _, _, router = _callers(harness)
    owner = harness.bundle.project_session
    harness.bundle.timeline_editing.replace_program_settings(
        program_settings=_settings(width=1_600),
        transaction_id="tx-dirty",
    )
    prepared = owner._prepare_execute(
        ProjectEditRequest(
            expected=owner.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(_settings(width=1_280)),),
            name="Prepared before Save",
            transaction_id="tx-before-save",
        )
    )
    assert isinstance(prepared, PreparedProjectCommit)
    before = owner.observe()
    routed = router.dispatch(
        caller._PrivateCallerInvocation(
            caller._PrivateCallerCommand.SAVE,
            harness.bundle.tab_id,
            harness.bundle.session_id,
            operation_id="save-operation",
        )
    )
    saved = routed.owner_result
    assert isinstance(saved, session_module.ProjectSessionOperationResult)
    assert saved.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert saved.operation_id == "save-operation"
    after = owner.observe()
    assert not after.state.is_dirty
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history == before.editing.history
    assert harness.storage.receipts[0].operation_id == "save-operation"
    assert harness.storage.receipts[0].session_id == harness.bundle.session_id

    stale = owner._commit_edit(prepared)
    assert stale.status is ProjectEditStatus.REJECTED
    assert stale.transaction_id == "tx-before-save"
    assert stale.error is not None
    assert stale.error.code is ProjectEditingErrorCode.PROJECT_STALE


def test_save_admission_rejects_old_prepare_before_publication_completes() -> None:
    harness = _harness(suffix="save-admission")
    owner = harness.bundle.project_session
    harness.bundle.timeline_editing.replace_program_settings(
        program_settings=_settings(width=1_600),
        transaction_id="tx-admission-dirty",
    )
    prepared_edit = owner._prepare_execute(
        ProjectEditRequest(
            expected=owner.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(_settings(width=1_280)),),
            name="Prepared before admission",
            transaction_id="tx-admission-stale",
        )
    )
    assert isinstance(prepared_edit, PreparedProjectCommit)

    class _AdmissionStorage:
        def __init__(self) -> None:
            self.stale_result = None
            self.saving_observation = None

        def publish(self, _prepared):
            self.saving_observation = owner.observe()
            self.stale_result = owner._commit_edit(prepared_edit)
            return None

    storage = _AdmissionStorage()
    lifecycle = caller._PrivateProjectLifecycleAdapter(owner=owner, storage=storage)
    bundle = caller._PrivateSessionRuntimeBundle(
        harness.bundle.tab_id,
        harness.bundle.session_id,
        owner,
        harness.bundle.timeline_editing,
        lifecycle,
    )
    _, _, router = _callers(_Harness(bundle, harness.storage))
    saved = router.dispatch(
        caller._PrivateCallerInvocation(
            caller._PrivateCallerCommand.SAVE,
            bundle.tab_id,
            bundle.session_id,
            operation_id="save-admission",
        )
    ).owner_result
    assert storage.saving_observation.state.status is session_module.ProjectSessionStatus.SAVING
    assert storage.stale_result.status is ProjectEditStatus.REJECTED
    assert storage.stale_result.transaction_id == "tx-admission-stale"
    assert storage.stale_result.error is not None
    assert storage.stale_result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert saved.status is session_module.ProjectSessionOperationStatus.COMMITTED


def test_storage_rejection_remains_typed_and_operation_correlated() -> None:
    error = ProjectStorageError(
        ProjectStorageErrorCode.WRITE_FAILED,
        "injected memory publication rejection",
        ProjectStoragePhase.WRITE,
        "save-rejected",
        Path("E:/projects/rejected.movix"),
    )
    harness = _harness(suffix="rejected", rejections=(error,))
    _, _, router = _callers(harness)
    harness.bundle.timeline_editing.replace_program_settings(
        program_settings=_settings(width=1_280),
        transaction_id="tx-rejected-dirty",
    )
    before = harness.bundle.project_session.observe()
    routed = router.dispatch(
        caller._PrivateCallerInvocation(
            caller._PrivateCallerCommand.SAVE,
            harness.bundle.tab_id,
            harness.bundle.session_id,
            operation_id="save-rejected",
        )
    )
    result = routed.owner_result
    assert isinstance(result, session_module.ProjectSessionOperationResult)
    assert result.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert result.operation_id == error.operation_id
    assert result.error is error
    after = harness.bundle.project_session.observe()
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history == before.editing.history
    assert after.state.is_dirty
    assert harness.storage.receipts == ()


def test_two_caller_bundles_isolate_edit_history_dirty_revision_save_and_close() -> None:
    first = _harness(suffix="isolation-a")
    second = _harness(suffix="isolation-b")
    _, _, router = _callers(first, second)
    second_before = second.bundle.project_session.observe()

    _dispatch_edit(
        router,
        first.bundle,
        operations=(ReplaceProgramSettingsEdit(_settings(width=1_280)),),
        name="A settings",
        transaction_id="tx-a",
    )
    router.dispatch(
        caller._PrivateCallerInvocation(
            caller._PrivateCallerCommand.SAVE,
            first.bundle.tab_id,
            first.bundle.session_id,
            operation_id="save-a",
        )
    )
    router.dispatch(
        caller._PrivateCallerInvocation(
            caller._PrivateCallerCommand.CLOSE,
            first.bundle.tab_id,
            first.bundle.session_id,
            operation_id="close-a",
        )
    )

    second_after = second.bundle.project_session.observe()
    assert second_after.state == second_before.state
    assert second_after.semantic_snapshot == second_before.semantic_snapshot
    assert second_after.editing == second_before.editing
    assert first.storage.receipts[0].session_id == first.bundle.session_id
    assert second.storage.receipts == ()


def test_terminal_old_facade_never_borrows_other_session_observation() -> None:
    first = _harness(suffix="terminal-a")
    second = _harness(suffix="terminal-b")
    _, provider, router = _callers(first, second)
    old_facade = first.bundle.project_session.editing
    last_active = old_facade.observe()
    terminal = router.dispatch(
        caller._PrivateCallerInvocation(
            caller._PrivateCallerCommand.CLOSE,
            first.bundle.tab_id,
            first.bundle.session_id,
            operation_id="close-terminal-a",
        )
    ).owner_result
    assert isinstance(terminal, session_module.ProjectSessionOperationResult)
    second_context = provider.resolve(
        tab_id=second.bundle.tab_id,
        session_id=second.bundle.session_id,
    )
    first_context = provider.resolve(
        tab_id=first.bundle.tab_id,
        session_id=first.bundle.session_id,
    )
    assert first_context.command_state.status is session_module.ProjectSessionStatus.CLOSED
    assert first_context.observation.editing is terminal.observation.editing
    assert old_facade.observe() is terminal.observation.editing
    assert old_facade.observe() == last_active
    assert old_facade.observe().version.session_id == first.bundle.session_id
    assert second_context.observation.editing.version.session_id == second.bundle.session_id

    rejected = old_facade.undo(expected=last_active.version)
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.SESSION_STALE
    assert rejected.observation is terminal.observation.editing


def test_private_caller_graph_has_no_second_state_container_or_legacy_owner() -> None:
    harness = _harness(suffix="shape")
    bundle = harness.bundle
    facade = bundle.project_session.editing
    assert facade.__slots__ == ("_port",)
    assert facade._port is bundle.project_session
    assert bundle.timeline_editing.__slots__ == (
        "_editing",
        "_owner",
        "_session_id",
        "_tab_id",
    )
    assert bundle.lifecycle.__slots__ == ("_owner", "_storage")
    assert bundle.timeline_editing._owner is bundle.lifecycle._owner is bundle.project_session
    assert harness.storage.__slots__ == ("_receipts", "_rejections")
    source = inspect.getsource(caller)
    for forbidden in (
        "DocumentSession(",
        "TimelineEditSession(",
        "EditHistory(",
        "LegacyV02SequenceProgramCandidate",
        "compatibility adapter",
    ):
        assert forbidden not in source


def test_private_caller_is_product_unreachable_and_public_facts_are_unchanged() -> None:
    root = Path(__file__).parents[2]
    owner_path = root / "src/movix/app/_project_session_caller.py"
    product_paths = [
        *(root / "src/movix/app").glob("*.py"),
        *(root / "src/movix/ui").rglob("*.py"),
        *(root / "examples").rglob("*.py"),
    ]
    for path in product_paths:
        if path == owner_path:
            continue
        assert "_project_session_caller" not in path.read_text(encoding="utf-8")

    for name in (
        "_PrivateCallerComposition",
        "_PrivateCallerRouter",
        "_PrivateCommandContextProvider",
        "_PrivateSessionRuntimeBundle",
        "_PrivateTimelineEditCoordinator",
    ):
        assert name not in app.__all__
        assert not hasattr(app, name)
    assert len(core.__all__) == len(set(core.__all__)) == 40
    assert len(editing.__all__) == len(set(editing.__all__)) == 21
    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert core.PROJECT_JSON_SCHEMA == "movix.project.v0.2"
    project = core.Project.create(name="Writer remains v0.2")
    assert project.to_dict()["schema"] == "movix.project.v0.2"
