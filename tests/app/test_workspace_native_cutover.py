from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import replace
import json
from fractions import Fraction
from pathlib import Path
from threading import Barrier, Event, Lock, get_ident

import pytest
import movix.app.workspace as workspace_module
import movix.app.project_session as project_session_module

from movix.app import (
    CloseDirtyDecision,
    CloseProjectTabRequest,
    CloseTaskDecision,
    LegacyMigrationDecision,
    LegacyTimelineObservation,
    CloseTaskAction,
    CommandId,
    CommandResultStatus,
    ContinueWorkspaceLifecycleRequest,
    DocumentSourceKind,
    ExitWorkspaceRequest,
    ExitTabDecision,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    OpenRecentProjectRequest,
    ProjectTabStatus,
    ProjectSessionOperationResult,
    ProjectSessionOperationStatus,
    ProjectSessionError,
    ProjectSessionErrorCode,
    ProjectSessionStatus,
    ReorderProjectTabsRequest,
    SaveWorkspaceProjectAsRequest,
    SaveWorkspaceProjectRequest,
    SwitchCurrentTabRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandContinuation,
    WorkspaceCommandRejectionCode,
    WorkspaceCommandRouter,
    WorkspaceCommandScope,
    WorkspaceCommandTarget,
    WorkspaceContinuationRejectionCode,
    WorkspaceLifecycleContinuation,
    WorkspaceLifecycleContinuationKind,
    WorkspaceLifecyclePendingKind,
    WorkspaceLifecycleResult,
    WorkspaceLifecycleResultStatus,
    WorkspaceOperationError,
    WorkspaceOperationErrorCode,
    WorkspaceOperationKind,
    WorkspaceOperationPhase,
)
from movix.app.project_storage import (
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    _ProjectPathInspectionPurpose,
    _ProjectPublicationDisposition,
)
from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
from movix.app.workspace import (
    ExitAggregateDecision,
    ExitLifecycleDelivery,
    ExitLifecycleDependencyAction,
    ExitLifecycleDependencyObservation,
    ExitLifecycleDependencyPlanItem,
    ExitTabObservation,
    ExitTabPlanItem,
    ExitTaskAction,
    ExitTaskKind,
    ExitTaskObservation,
    ExitTaskPhase,
    ExitTaskPlanItem,
    ExitWorkspacePlan,
    WorkspaceInvariantError,
)
from movix.core import (
    FrameRate,
    PROJECT_JSON_LEGACY_SCHEMAS,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectMigrationError,
    ProjectMigrationErrorCode,
    ProjectMigrationIntent,
    ProjectMigrationMode,
)
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    ProjectEditingErrorCode,
    ReplaceProgramSettingsEdit,
)


EXIT_PUBLIC_API_FAMILY = (
    "WorkspaceLifecycleDecision",
    "ExitLifecycleDependencyAction",
    "ExitTaskKind",
    "ExitTaskPhase",
    "ExitTaskAction",
    "ExitLifecycleDependencyObservation",
    "ExitTaskObservation",
    "ExitTabObservation",
    "ExitAggregateDecision",
    "ExitLifecycleDelivery",
    "ExitTabPlanItem",
    "ExitLifecycleDependencyPlanItem",
    "ExitTaskPlanItem",
    "ExitWorkspacePlan",
)


def test_exit_public_api_family_is_exact_at_package_root() -> None:
    import movix.app as app_module

    assert len(app_module.__all__) == 132
    assert len(set(app_module.__all__)) == 132
    for name in EXIT_PUBLIC_API_FAMILY:
        assert name in app_module.__all__
        assert getattr(app_module, name) is getattr(workspace_module, name)


def settings(*, width: int = 1_920) -> ProgramSettings:
    return ProgramSettings(
        FrameRate(25, 1),
        ProgramCanvas(width, 1_080, Fraction(1, 1)),
    )


def legacy_project_bytes(*, name: str = "Legacy") -> bytes:
    return json.dumps(
        {
            "schema": "movix.project.v0.2",
            "id": "legacy-project",
            "name": name,
            "assets": [],
            "timelines": [],
            "main_timeline_id": None,
            "metadata": {},
        }
    ).encode("utf-8")


def exact_empty_legacy_intent(decision: LegacyMigrationDecision) -> ProjectMigrationIntent:
    return ProjectMigrationIntent(
        ProjectMigrationMode.CREATE_EMPTY_GRAPH,
        decision.sequence_id,
        "Migrated Sequence",
        decision.timeline_id,
        "Migrated Timeline",
        settings(),
    )


def new_project(workspace: Workspace, path: Path, name: str = "Project"):
    return workspace.new_project(
        NewWorkspaceProjectRequest(
            name,
            f"{name} Sequence",
            f"{name} Timeline",
            path,
            False,
            settings(),
            workspace.observe().workspace_revision,
        )
    )


def exact_target(tab) -> WorkspaceCommandTarget:
    return WorkspaceCommandTarget(
        tab.tab_id,
        tab.session_id,
        tab.runtime_id,
        tab.runtime_generation,
        tab.tab_revision,
        tab.session_revision,
        tab.project_revision,
        tab.runtime_revision,
        0,
    )


def edit_settings(workspace: Workspace, tab, *, width: int):
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.editing.observe()
    return session.editing.execute(
        ProjectEditRequest(
            expected=observation.version,
            operations=(ReplaceProgramSettingsEdit(settings(width=width)),),
            name="Canvas",
        )
    )


def request_close_tab(workspace: Workspace, tab_id: str):
    state = workspace.observe()
    tab = next(tab for tab in state.tabs if tab.tab_id == tab_id)
    return workspace.close_tab(
        CloseProjectTabRequest(
            tab.tab_id,
            tab.session_id,
            state.workspace_revision,
            tab.tab_revision,
            tab.session_revision,
            tab.runtime_id,
            tab.runtime_revision,
            tab.runtime_generation,
        )
    )


def test_clean_close_uses_exact_acceptance_and_unified_terminal_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    target = (tmp_path / "clean-close.movix").resolve()
    new_project(workspace, target)
    before = workspace.observe()
    tab = before.tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    prepare_calls = 0
    begin_calls = 0
    terminal_calls = 0
    acceptance_states = []
    session_type = type(session)
    real_prepare = session_type._prepare_close_state
    real_begin = session_type._begin_close_state
    real_terminal = session_type._commit_close_state
    real_accepted = workspace._commit_accepted_close

    def count_prepare(exact_session, *args, **kwargs):
        nonlocal prepare_calls
        if exact_session is session:
            prepare_calls += 1
        return real_prepare(exact_session, *args, **kwargs)

    def count_begin(exact_session, *args, **kwargs):
        nonlocal begin_calls
        if exact_session is session:
            begin_calls += 1
        return real_begin(exact_session, *args, **kwargs)

    def count_terminal(exact_session, *args, **kwargs):
        nonlocal terminal_calls
        if exact_session is session:
            terminal_calls += 1
        return real_terminal(exact_session, *args, **kwargs)

    def capture_acceptance(*args, **kwargs):
        acceptance_states.append(workspace.observe())
        assert kwargs.get("clean") is not None
        return real_accepted(*args, **kwargs)

    def unexpected_io(*args, **kwargs):
        raise AssertionError("clean Close must not perform storage I/O")

    monkeypatch.setattr(session_type, "_prepare_close_state", count_prepare)
    monkeypatch.setattr(session_type, "_begin_close_state", count_begin)
    monkeypatch.setattr(session_type, "_commit_close_state", count_terminal)
    monkeypatch.setattr(workspace, "_commit_accepted_close", capture_acceptance)
    monkeypatch.setattr(workspace._storage, "prepare_publication", unexpected_io)
    monkeypatch.setattr(workspace._storage, "publish_prepared", unexpected_io)
    committed = request_close_tab(workspace, tab.tab_id)

    assert len(acceptance_states) == 1
    accepted = acceptance_states[0]
    assert accepted.tabs[0].status is ProjectTabStatus.CLOSING
    assert accepted.workspace_revision == before.workspace_revision + 2
    assert accepted.tabs[0].tab_revision == tab.tab_revision + 2
    assert accepted.tabs[0].session_revision == tab.session_revision + 2
    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.workspace_state.workspace_revision == before.workspace_revision + 3
    assert committed.workspace_state.tabs == ()
    assert committed.workspace_state.current_tab_id is None
    assert committed.project_session_result is not None
    assert committed.project_session_result.observation.state.status is ProjectSessionStatus.CLOSED
    assert prepare_calls == begin_calls == terminal_calls == 1


def test_preview_teardown_failure_retries_same_close_operation_remaining_steps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "preview-teardown-failure.movix").resolve())
    tab = workspace.observe().tabs[0]

    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    session_type = type(session)
    real_prepare = session_type._prepare_close_state
    real_begin = session_type._begin_close_state
    real_terminal = session_type._commit_close_state
    calls = {"prepare": 0, "begin": 0, "terminal": 0}

    def count_prepare(exact_session, *args, **kwargs):
        if exact_session is session:
            calls["prepare"] += 1
        return real_prepare(exact_session, *args, **kwargs)

    def count_begin(exact_session, *args, **kwargs):
        if exact_session is session:
            calls["begin"] += 1
        return real_begin(exact_session, *args, **kwargs)

    def count_terminal(exact_session, *args, **kwargs):
        if exact_session is session:
            calls["terminal"] += 1
        return real_terminal(exact_session, *args, **kwargs)

    monkeypatch.setattr(session_type, "_prepare_close_state", count_prepare)
    monkeypatch.setattr(session_type, "_begin_close_state", count_begin)
    monkeypatch.setattr(session_type, "_commit_close_state", count_terminal)

    class FailOncePreviewTeardown:
        calls = 0

        def teardown_preview(self) -> None:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("preview teardown failed")

    port = FailOncePreviewTeardown()
    workspace._bind_preview_teardown(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
        runtime_id=tab.runtime_id,
        runtime_generation=tab.runtime_generation,
        port=port,
    )

    with pytest.raises(RuntimeError, match="preview teardown failed"):
        request_close_tab(workspace, tab.tab_id)

    stopped = workspace.observe()
    assert port.calls == 1
    assert len(stopped.tabs) == 1
    assert stopped.tabs[0].tab_id == tab.tab_id
    assert stopped.tabs[0].status is ProjectTabStatus.CLOSING
    assert stopped.operation_error is not None
    assert stopped.operation_error.phase is WorkspaceOperationPhase.TEARING_DOWN
    assert len(stopped.operations) == 1
    operation_id = stopped.operations[0].operation_id

    committed = workspace._retry_close_teardown(
        operation_id=operation_id,
        tab_id=tab.tab_id,
        session_id=tab.session_id,
        runtime_id=tab.runtime_id,
        runtime_generation=tab.runtime_generation,
    )

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.workspace_state.tabs == ()
    assert port.calls == 2
    assert calls == {"prepare": 1, "begin": 1, "terminal": 1}

    replay = workspace._retry_close_teardown(
        operation_id=operation_id,
        tab_id=tab.tab_id,
        session_id=tab.session_id,
        runtime_id=tab.runtime_id,
        runtime_generation=tab.runtime_generation,
    )
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert calls == {"prepare": 1, "begin": 1, "terminal": 1}


@pytest.mark.parametrize(
    "decision",
    (ExitTabDecision.DISCARD, ExitTabDecision.SAVE),
)
def test_dirty_close_preview_teardown_retry_keeps_same_operation(
    tmp_path: Path,
    decision: ExitTabDecision,
) -> None:
    workspace = Workspace()
    target = (tmp_path / f"dirty-{decision.value}-teardown.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_281)
    tab = workspace.observe().tabs[0]

    class FailOncePreviewTeardown:
        calls = 0

        def teardown_preview(self) -> None:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("dirty preview teardown failed")

    port = FailOncePreviewTeardown()
    workspace._bind_preview_teardown(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
        runtime_id=tab.runtime_id,
        runtime_generation=tab.runtime_generation,
        port=port,
    )
    pending = request_close_tab(workspace, tab.tab_id)

    with pytest.raises(RuntimeError, match="dirty preview teardown failed"):
        workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                pending.continuation,
                dirty_decision=decision,
            )
        )

    stopped = workspace.observe()
    stopped_tab = stopped.tabs[0]
    assert stopped_tab.status is ProjectTabStatus.CLOSING
    assert stopped_tab.operation_id == pending.operation_id
    committed = workspace._retry_close_teardown(
        operation_id=pending.operation_id,
        tab_id=stopped_tab.tab_id,
        session_id=stopped_tab.session_id,
        runtime_id=stopped_tab.runtime_id,
        runtime_generation=stopped_tab.runtime_generation,
    )

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.workspace_state.tabs == ()
    assert port.calls == 2


def test_permanent_preview_teardown_failure_rejects_wrong_owner_and_keeps_tabs(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "teardown-a.movix").resolve(), "A")
    new_project(workspace, (tmp_path / "teardown-b.movix").resolve(), "B")
    a, b = workspace.observe().tabs

    class PermanentPreviewTeardown:
        calls = 0

        def teardown_preview(self) -> None:
            self.calls += 1
            raise RuntimeError("permanent preview teardown failure")

    port = PermanentPreviewTeardown()
    workspace._bind_preview_teardown(
        tab_id=a.tab_id,
        session_id=a.session_id,
        runtime_id=a.runtime_id,
        runtime_generation=a.runtime_generation,
        port=port,
    )
    with pytest.raises(RuntimeError, match="permanent preview teardown failure"):
        request_close_tab(workspace, a.tab_id)
    stopped = workspace.observe()
    operation_id = stopped.tabs[0].operation_id

    wrong = workspace._retry_close_teardown(
        operation_id=operation_id,
        tab_id=a.tab_id,
        session_id=a.session_id,
        runtime_id=b.runtime_id,
        runtime_generation=a.runtime_generation,
    )
    assert wrong.status is WorkspaceLifecycleResultStatus.REJECTED
    assert wrong.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert port.calls == 1

    with pytest.raises(RuntimeError, match="permanent preview teardown failure"):
        workspace._retry_close_teardown(
            operation_id=operation_id,
            tab_id=a.tab_id,
            session_id=a.session_id,
            runtime_id=a.runtime_id,
            runtime_generation=a.runtime_generation,
        )
    retained = workspace.observe()
    retained_a = next(item for item in retained.tabs if item.tab_id == a.tab_id)
    retained_b = next(item for item in retained.tabs if item.tab_id == b.tab_id)
    assert retained_a.status is ProjectTabStatus.CLOSING
    assert retained_b.status is ProjectTabStatus.READY
    assert retained_b.tab_revision == b.tab_revision
    assert port.calls == 2


def test_aggregate_exit_preview_teardown_retry_resumes_only_failed_child(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "exit-teardown-a.movix").resolve(), "A")
    new_project(workspace, (tmp_path / "exit-teardown-b.movix").resolve(), "B")
    a, b = workspace.observe().tabs
    sessions = {
        item.session_id: workspace.get_project_session(
            tab_id=item.tab_id,
            session_id=item.session_id,
        )
        for item in (a, b)
    }
    counts = {
        session_id: {"prepare": 0, "begin": 0, "terminal": 0}
        for session_id in sessions
    }
    session_type = type(next(iter(sessions.values())))
    real_prepare = session_type._prepare_close_state
    real_begin = session_type._begin_close_state
    real_terminal = session_type._commit_close_state

    def count_prepare(session, *args, **kwargs):
        counts[session.session_id]["prepare"] += 1
        return real_prepare(session, *args, **kwargs)

    def count_begin(session, *args, **kwargs):
        counts[session.session_id]["begin"] += 1
        return real_begin(session, *args, **kwargs)

    def count_terminal(session, *args, **kwargs):
        counts[session.session_id]["terminal"] += 1
        return real_terminal(session, *args, **kwargs)

    monkeypatch.setattr(session_type, "_prepare_close_state", count_prepare)
    monkeypatch.setattr(session_type, "_begin_close_state", count_begin)
    monkeypatch.setattr(session_type, "_commit_close_state", count_terminal)

    class FailOncePreviewTeardown:
        calls = 0

        def teardown_preview(self) -> None:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("exit preview teardown failed")

    class CountingPreviewTeardown:
        calls = 0

        def teardown_preview(self) -> None:
            self.calls += 1

    fail_once = FailOncePreviewTeardown()
    counting = CountingPreviewTeardown()
    for tab, port in ((a, fail_once), (b, counting)):
        workspace._bind_preview_teardown(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
            port=port,
        )

    with pytest.raises(RuntimeError, match="exit preview teardown failed"):
        workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )

    stopped = workspace.observe()
    assert stopped.status is workspace_module.WorkspaceStatus.EXITING
    assert tuple(item.tab_id for item in stopped.tabs) == (a.tab_id, b.tab_id)
    operation_id = stopped.exit_delivery.operation_id
    committed = workspace._retry_exit_teardown(operation_id=operation_id)

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.workspace_state.status is workspace_module.WorkspaceStatus.CLOSED
    assert committed.workspace_state.tabs == ()
    assert fail_once.calls == 2
    assert counting.calls == 1
    assert counts == {
        a.session_id: {"prepare": 1, "begin": 1, "terminal": 1},
        b.session_id: {"prepare": 1, "begin": 1, "terminal": 1},
    }


def test_permanent_exit_preview_teardown_failure_keeps_aggregate_pending(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "exit-permanent-a.movix").resolve(), "A")
    new_project(workspace, (tmp_path / "exit-permanent-b.movix").resolve(), "B")
    a, b = workspace.observe().tabs

    class PermanentPreviewTeardown:
        calls = 0

        def teardown_preview(self) -> None:
            self.calls += 1
            raise RuntimeError("permanent exit preview teardown failure")

    port = PermanentPreviewTeardown()
    workspace._bind_preview_teardown(
        tab_id=a.tab_id,
        session_id=a.session_id,
        runtime_id=a.runtime_id,
        runtime_generation=a.runtime_generation,
        port=port,
    )
    with pytest.raises(
        RuntimeError,
        match="permanent exit preview teardown failure",
    ):
        workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
    stopped = workspace.observe()
    operation_id = stopped.exit_delivery.operation_id
    with pytest.raises(
        RuntimeError,
        match="permanent exit preview teardown failure",
    ):
        workspace._retry_exit_teardown(operation_id=operation_id)

    retained = workspace.observe()
    assert retained.status is workspace_module.WorkspaceStatus.EXITING
    assert tuple(item.tab_id for item in retained.tabs) == (a.tab_id, b.tab_id)
    assert retained.exit_delivery.operation_id == operation_id
    assert retained.exit_delivery.result_status is WorkspaceLifecycleResultStatus.PENDING
    assert retained.operation_error is not None
    assert retained.operation_error.operation_id == operation_id
    assert port.calls == 2


@pytest.mark.parametrize("close_path", ("clean", "cancel", "discard", "save"))
def test_close_materialization_and_resolver_stay_outside_workspace_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    close_path: str,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    target = (tmp_path / f"close-lock-{close_path}.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    if close_path != "clean":
        edit_settings(workspace, tab, width=1_281)
        tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    session_type = type(session)
    resolver_calls = 0

    def assert_unlocked(callable_):
        def checked(*args, **kwargs):
            assert not workspace._lock._is_owned()
            return callable_(*args, **kwargs)

        return checked

    real_resolver = session_type._resolve_close_completion

    def checked_resolver(*args, **kwargs):
        nonlocal resolver_calls
        assert not workspace._lock._is_owned()
        resolver_calls += 1
        return real_resolver(*args, **kwargs)

    monkeypatch.setattr(
        project_session_module,
        "clone_target_project",
        assert_unlocked(project_session_module.clone_target_project),
    )
    monkeypatch.setattr(
        project_session_module,
        "create_project_semantic_snapshot",
        assert_unlocked(project_session_module.create_project_semantic_snapshot),
    )
    monkeypatch.setattr(session_type, "_resolve_close_completion", checked_resolver)

    pending = request_close_tab(workspace, tab.tab_id)
    if close_path == "clean":
        result = pending
    else:
        assert pending.continuation is not None
        if close_path == "cancel":
            request = ContinueWorkspaceLifecycleRequest(
                pending.continuation,
                cancel=True,
            )
        else:
            request = ContinueWorkspaceLifecycleRequest(
                pending.continuation,
                dirty_decision=(
                    ExitTabDecision.DISCARD
                    if close_path == "discard"
                    else ExitTabDecision.SAVE
                ),
            )
        result = workspace.continue_lifecycle(request)

    assert result.status is (
        WorkspaceLifecycleResultStatus.CANCELLED
        if close_path == "cancel"
        else WorkspaceLifecycleResultStatus.COMMITTED
    )
    assert resolver_calls >= 1


@pytest.mark.parametrize("phase", ("cancel", "accept", "terminal"))
def test_close_state_completion_is_atomic_with_workspace_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / f"close-atomic-{phase}.movix").resolve())
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_282)
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    method_name = {
        "cancel": "_cancel_close_state",
        "accept": "_begin_close_state",
        "terminal": "_commit_close_state",
    }[phase]
    session_type = type(session)
    real_method = getattr(session_type, method_name)
    state_completed = Event()
    release_state = Event()

    def block_after_state_completion(*args, **kwargs):
        completion = real_method(*args, **kwargs)
        state_completed.set()
        if not release_state.wait(timeout=5):
            raise AssertionError("Close state completion gate was not released")
        return completion

    monkeypatch.setattr(session_type, method_name, block_after_state_completion)
    request = ContinueWorkspaceLifecycleRequest(
        pending.continuation,
        cancel=phase == "cancel",
        dirty_decision=(None if phase == "cancel" else ExitTabDecision.DISCARD),
    )
    with ThreadPoolExecutor(max_workers=2) as executor:
        lifecycle_future = executor.submit(workspace.continue_lifecycle, request)
        assert state_completed.wait(timeout=5)
        observer_future = executor.submit(workspace.observe)
        with pytest.raises(FutureTimeoutError):
            observer_future.result(timeout=0.05)
        release_state.set()
        result = lifecycle_future.result(timeout=5)
        observed = observer_future.result(timeout=5)

    if phase == "cancel":
        assert result.status is WorkspaceLifecycleResultStatus.CANCELLED
        assert len(observed.tabs) == 1
        assert observed.tabs[0].status is ProjectTabStatus.READY
        assert observed == result.workspace_state
    elif phase == "accept":
        assert result.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert len(observed.tabs) == 1
        assert observed.tabs[0].status is ProjectTabStatus.CLOSING
        assert observed.tabs[0].session_revision == (
            pending.decision.expected_session_revision + 1
        )
    else:
        assert result.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert observed.tabs == ()
        assert observed == result.workspace_state


def test_clean_close_noncurrent_tab_preserves_current_tab(tmp_path: Path) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "clean-a.movix").resolve(), "A")
    new_project(workspace, (tmp_path / "clean-b.movix").resolve(), "B")
    before = workspace.observe()
    a_tab, b_tab = before.tabs
    b_session = workspace.get_project_session(
        tab_id=b_tab.tab_id,
        session_id=b_tab.session_id,
    )
    b_before = b_session.observe()

    committed = request_close_tab(workspace, a_tab.tab_id)

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.workspace_state.current_tab_id == b_tab.tab_id
    assert committed.workspace_state.tabs == (b_tab,)
    assert b_session.observe().state == b_before.state
    assert b_session.observe().project.to_dict() == b_before.project.to_dict()


@pytest.fixture
def workspace_lifecycle_result_parts(tmp_path: Path):
    workspace = Workspace()
    new_project(workspace, (tmp_path / "result.movix").resolve())
    state = workspace.observe()
    tab = state.tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    operation_id = "workspace-operation"
    decision = LegacyMigrationDecision(
        "legacy-decision",
        operation_id,
        (tmp_path / "legacy.movix").resolve(),
        "movix.project.v0.2",
        ProjectMigrationMode.CREATE_EMPTY_GRAPH,
        "sequence-id",
        "timeline-id",
        None,
    )
    continuation = WorkspaceLifecycleContinuation(
        "legacy-continuation",
        WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION,
        operation_id,
        decision.decision_id,
    )
    observation = session.observe()
    inner_no_op = ProjectSessionOperationResult(
        ProjectSessionOperationStatus.NO_OP,
        None,
        tab.session_id,
        observation,
    )
    inner_committed = ProjectSessionOperationResult(
        ProjectSessionOperationStatus.COMMITTED,
        "inner-operation",
        tab.session_id,
        observation,
    )
    error = WorkspaceOperationError(
        WorkspaceOperationErrorCode.OPERATION_STALE,
        "Workspace operation is stale",
        WorkspaceOperationPhase.PREPARING,
        state.workspace_id,
        operation_id,
    )
    return {
        "state": state,
        "operation_id": operation_id,
        "decision": decision,
        "continuation": continuation,
        "inner_no_op": inner_no_op,
        "inner_committed": inner_committed,
        "error": error,
    }


def workspace_lifecycle_result(parts, **overrides) -> WorkspaceLifecycleResult:
    values = {
        "status": WorkspaceLifecycleResultStatus.NO_OP,
        "operation_id": None,
        "workspace_state": parts["state"],
    }
    values.update(overrides)
    return WorkspaceLifecycleResult(**values)


def lifecycle_continuation(
    kind: WorkspaceLifecycleContinuationKind,
    **overrides,
) -> WorkspaceLifecycleContinuation:
    values = {
        "continuation_id": "continuation-id",
        "kind": kind,
        "operation_id": "operation-id",
        "decision_id": "decision-id",
    }
    if kind in (
        WorkspaceLifecycleContinuationKind.CLOSE_DIRTY,
        WorkspaceLifecycleContinuationKind.CLOSE_TASK,
    ):
        values.update(
            tab_id="tab-id",
            session_id="session-id",
            expected_tab_revision=1,
            expected_session_revision=2,
            runtime_id="runtime-id",
            expected_runtime_revision=3,
            expected_runtime_generation=4,
        )
    elif kind is WorkspaceLifecycleContinuationKind.EXIT_APPLICATION:
        values["workspace_id"] = "workspace-id"
    values.update(overrides)
    return WorkspaceLifecycleContinuation(**values)


def migration_intent() -> ProjectMigrationIntent:
    return ProjectMigrationIntent(
        ProjectMigrationMode.CREATE_EMPTY_GRAPH,
        "sequence-id",
        "Sequence",
        "timeline-id",
        "Timeline",
        settings(),
    )


def legacy_timeline_observation(**overrides) -> LegacyTimelineObservation:
    values = {
        "timeline_id": "legacy-timeline-id",
        "name": "Legacy Timeline",
        "edit_rate": FrameRate(25, 1),
    }
    values.update(overrides)
    return LegacyTimelineObservation(**values)


def legacy_migration_decision(
    tmp_path: Path, **overrides
) -> LegacyMigrationDecision:
    values = {
        "decision_id": "legacy-decision-id",
        "operation_id": "legacy-operation-id",
        "path": (tmp_path / "legacy.movix").resolve(),
        "source_schema": PROJECT_JSON_LEGACY_SCHEMAS[0],
        "required_mode": ProjectMigrationMode.CREATE_EMPTY_GRAPH,
        "sequence_id": "sequence-id",
        "timeline_id": "target-timeline-id",
        "source_timeline": None,
    }
    values.update(overrides)
    return LegacyMigrationDecision(**values)


def close_dirty_decision(tmp_path: Path, **overrides) -> CloseDirtyDecision:
    values = {
        "decision_id": "close-dirty-decision-id",
        "operation_id": "close-operation-id",
        "tab_id": "tab-id",
        "session_id": "session-id",
        "expected_tab_revision": 1,
        "expected_session_revision": 2,
        "runtime_id": "runtime-id",
        "expected_runtime_revision": 3,
        "expected_runtime_generation": 4,
        "semantic_sha256": "a" * 64,
        "path": (tmp_path / "project.movix").resolve(),
        "allowed": (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
    }
    values.update(overrides)
    return CloseDirtyDecision(**values)


def close_task_decision(**overrides) -> CloseTaskDecision:
    values = {
        "decision_id": "close-task-decision-id",
        "operation_id": "close-operation-id",
        "tab_id": "tab-id",
        "session_id": "session-id",
        "expected_tab_revision": 1,
        "expected_session_revision": 2,
        "runtime_id": "runtime-id",
        "expected_runtime_revision": 3,
        "expected_runtime_generation": 4,
        "task_observation_id": "task-observation-id",
        "allowed": (
            CloseTaskAction.WAIT,
            CloseTaskAction.CANCEL,
            CloseTaskAction.RETURN_TO_EDITING,
        ),
    }
    values.update(overrides)
    return CloseTaskDecision(**values)


def exit_lifecycle_dependency(**overrides) -> ExitLifecycleDependencyObservation:
    values = {
        "owner_operation_id": "owner-operation-id",
        "operation_kind": WorkspaceOperationKind.SAVE_PROJECT,
        "status": ProjectSessionStatus.SAVING,
        "display_label": "Saving Project",
        "wait_summary": "Wait for the existing save to finish",
        "allowed": (ExitLifecycleDependencyAction.WAIT,),
    }
    values.update(overrides)
    return ExitLifecycleDependencyObservation(**values)


def exit_task_observation(**overrides) -> ExitTaskObservation:
    values = {
        "task_observation_id": "task-observation-id",
        "kind": ExitTaskKind.EXPORT,
        "phase": ExitTaskPhase.RUNNING,
        "display_label": "Export",
        "phase_label": "Running",
        "allowed": (ExitTaskAction.WAIT,),
        "action_summaries": (
            (ExitTaskAction.WAIT, "Wait for Export to finish"),
        ),
    }
    values.update(overrides)
    return ExitTaskObservation(**values)


def exit_tab_observation(tmp_path: Path, **overrides) -> ExitTabObservation:
    values = {
        "tab_id": "exit-tab-id",
        "session_id": "exit-session-id",
        "expected_tab_revision": 1,
        "expected_session_revision": 2,
        "runtime_id": "exit-runtime-id",
        "expected_runtime_revision": 3,
        "expected_runtime_generation": 4,
        "display_name": "Exit Project",
        "path": (tmp_path / "exit-project.movix").resolve(),
        "is_dirty": True,
        "semantic_sha256": "b" * 64,
        "has_attention": False,
        "allowed": (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
        "lifecycle_dependency": None,
        "tasks": (),
    }
    values.update(overrides)
    return ExitTabObservation(**values)


def exit_aggregate_decision(
    tmp_path: Path, *, workspace_id: str = "workspace-id", **overrides
) -> ExitAggregateDecision:
    values = {
        "decision_id": "exit-decision-id",
        "operation_id": "exit-operation-id",
        "workspace_id": workspace_id,
        "tabs": (exit_tab_observation(tmp_path),),
    }
    values.update(overrides)
    return ExitAggregateDecision(**values)


def exit_workspace_plan(**overrides) -> ExitWorkspacePlan:
    values = {
        "workspace_id": "workspace-id",
        "operation_id": "exit-operation-id",
        "decision_id": "exit-decision-id",
        "tab_items": (
            ExitTabPlanItem(
                "exit-tab-id",
                "exit-session-id",
                ExitTabDecision.SAVE,
            ),
        ),
        "lifecycle_items": (),
        "task_items": (),
    }
    values.update(overrides)
    return ExitWorkspacePlan(**values)


def exit_action_summaries(
    allowed: tuple[ExitTaskAction, ...],
) -> tuple[tuple[ExitTaskAction, str], ...]:
    return tuple((action, f"{action.value.title()} task safely") for action in allowed)


def exit_tab_from_workspace(
    workspace: Workspace,
    tab,
    *,
    lifecycle_dependency: ExitLifecycleDependencyObservation | None = None,
    tasks: tuple[ExitTaskObservation, ...] = (),
) -> ExitTabObservation:
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    assert observation.semantic_snapshot is not None
    return ExitTabObservation(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
        expected_tab_revision=tab.tab_revision,
        expected_session_revision=tab.session_revision,
        runtime_id=tab.runtime_id,
        expected_runtime_revision=tab.runtime_revision,
        expected_runtime_generation=tab.runtime_generation,
        display_name=tab.display_name,
        path=tab.path,
        is_dirty=tab.is_dirty,
        semantic_sha256=observation.semantic_snapshot.sha256,
        has_attention=(
            tab.has_attention
            or lifecycle_dependency is not None
            or bool(tasks)
        ),
        allowed=(
            ()
            if lifecycle_dependency is not None or not tab.is_dirty
            else (ExitTabDecision.SAVE, ExitTabDecision.DISCARD)
        ),
        lifecycle_dependency=lifecycle_dependency,
        tasks=tasks,
    )


@pytest.fixture
def exit_plan_gate_parts(tmp_path: Path):
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    for name in ("A", "B", "C", "D", "E"):
        created = new_project(
            workspace,
            (tmp_path / f"{name.lower()}.movix").resolve(),
            name,
        )
        assert created.status is WorkspaceLifecycleResultStatus.COMMITTED
    initial = workspace.observe()
    edit_settings(workspace, initial.tabs[0], width=1_801)
    edit_settings(workspace, initial.tabs[1], width=1_802)
    state = workspace.observe()
    a_tab, b_tab, c_tab, d_tab, e_tab = state.tabs
    c_dependency = exit_lifecycle_dependency(
        owner_operation_id="existing-save-operation",
        operation_kind=WorkspaceOperationKind.SAVE_PROJECT,
        status=ProjectSessionStatus.SAVING,
        display_label="Saving C",
    )
    d_dependency = exit_lifecycle_dependency(
        owner_operation_id="existing-close-operation",
        operation_kind=WorkspaceOperationKind.CLOSE_TAB,
        status=ProjectSessionStatus.CLOSING,
        display_label="Closing D",
    )
    export_allowed = (ExitTaskAction.WAIT, ExitTaskAction.CANCEL)
    export_task = exit_task_observation(
        task_observation_id="export-task-observation",
        kind=ExitTaskKind.EXPORT,
        phase=ExitTaskPhase.RUNNING,
        display_label="Export E",
        allowed=export_allowed,
        action_summaries=exit_action_summaries(export_allowed),
    )
    candidate_allowed = (ExitTaskAction.ABANDON,)
    candidate_task = exit_task_observation(
        task_observation_id="ai-candidate-observation",
        kind=ExitTaskKind.AI,
        phase=ExitTaskPhase.CANDIDATE_READY,
        display_label="AI Candidate E",
        phase_label="Candidate ready",
        allowed=candidate_allowed,
        action_summaries=exit_action_summaries(candidate_allowed),
    )
    tabs = (
        exit_tab_from_workspace(workspace, a_tab),
        exit_tab_from_workspace(workspace, b_tab),
        exit_tab_from_workspace(
            workspace,
            c_tab,
            lifecycle_dependency=c_dependency,
        ),
        exit_tab_from_workspace(
            workspace,
            d_tab,
            lifecycle_dependency=d_dependency,
        ),
        exit_tab_from_workspace(
            workspace,
            e_tab,
            tasks=(export_task, candidate_task),
        ),
    )
    decision = ExitAggregateDecision(
        "exit-gate-decision",
        "exit-gate-operation",
        state.workspace_id,
        tabs,
    )
    continuation = WorkspaceLifecycleContinuation(
        "exit-gate-continuation",
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
        decision.operation_id,
        decision.decision_id,
        workspace_id=state.workspace_id,
    )
    plan = ExitWorkspacePlan(
        state.workspace_id,
        decision.operation_id,
        decision.decision_id,
        tab_items=(
            ExitTabPlanItem(
                b_tab.tab_id,
                b_tab.session_id,
                ExitTabDecision.DISCARD,
            ),
            ExitTabPlanItem(
                a_tab.tab_id,
                a_tab.session_id,
                ExitTabDecision.SAVE,
            ),
        ),
        lifecycle_items=(
            ExitLifecycleDependencyPlanItem(
                d_tab.tab_id,
                d_tab.session_id,
                d_dependency.owner_operation_id,
                ExitLifecycleDependencyAction.WAIT,
            ),
            ExitLifecycleDependencyPlanItem(
                c_tab.tab_id,
                c_tab.session_id,
                c_dependency.owner_operation_id,
                ExitLifecycleDependencyAction.WAIT,
            ),
        ),
        task_items=(
            ExitTaskPlanItem(
                e_tab.tab_id,
                e_tab.runtime_id,
                candidate_task.task_observation_id,
                ExitTaskAction.ABANDON,
            ),
            ExitTaskPlanItem(
                e_tab.tab_id,
                e_tab.runtime_id,
                export_task.task_observation_id,
                ExitTaskAction.CANCEL,
            ),
        ),
    )
    return {
        "workspace": workspace,
        "storage": storage,
        "state": state,
        "tabs": state.tabs,
        "decision": decision,
        "continuation": continuation,
        "plan": plan,
    }


@pytest.fixture
def real_exit_plan_gate_parts(tmp_path: Path):
    workspace = Workspace()
    for name in ("Gate A", "Gate B"):
        assert new_project(
            workspace,
            (tmp_path / f"{name.lower().replace(' ', '-')}.movix").resolve(),
            name,
        ).status is WorkspaceLifecycleResultStatus.COMMITTED
    initial = workspace.observe()
    edit_settings(workspace, initial.tabs[0], width=1_811)
    edit_settings(workspace, initial.tabs[1], width=1_812)
    evidence = workspace._build_exit_aggregate_evidence(
        operation_id="real-exit-gate-operation"
    )
    assert evidence is not None
    decision = evidence.decision
    continuation = WorkspaceLifecycleContinuation(
        "real-exit-gate-continuation",
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
        decision.operation_id,
        decision.decision_id,
        workspace_id=decision.workspace_id,
    )
    plan = ExitWorkspacePlan(
        decision.workspace_id,
        decision.operation_id,
        decision.decision_id,
        tab_items=tuple(
            ExitTabPlanItem(
                tab.tab_id,
                tab.session_id,
                ExitTabDecision.SAVE,
            )
            for tab in reversed(decision.tabs)
        ),
        lifecycle_items=(),
        task_items=(),
    )
    revision_before_registration = workspace._revision
    pending = workspace._register_pending_exit(evidence, continuation)
    return {
        "workspace": workspace,
        "decision": decision,
        "continuation": continuation,
        "plan": plan,
        "pending": pending,
        "revision_before_registration": revision_before_registration,
    }


def forge_exit_plan_items(
    plan: ExitWorkspacePlan,
    field_name: str,
    items: tuple,
) -> ExitWorkspacePlan:
    forged = replace(plan)
    object.__setattr__(forged, field_name, items)
    return forged


def test_exit_owner_builder_observes_all_tabs_in_workspace_order(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    for name in ("A", "B", "C"):
        assert new_project(
            workspace,
            (tmp_path / f"owner-{name.lower()}.movix").resolve(),
            name,
        ).status is WorkspaceLifecycleResultStatus.COMMITTED
    initial = workspace.observe()
    edit_settings(workspace, initial.tabs[0], width=1_701)
    edit_settings(workspace, initial.tabs[1], width=1_702)
    state = workspace.observe()

    evidence = workspace._build_exit_aggregate_evidence(
        operation_id="exit-owner-observation"
    )

    assert evidence is not None
    assert evidence.decision.workspace_id == state.workspace_id
    assert tuple(tab.tab_id for tab in evidence.decision.tabs) == tuple(
        tab.tab_id for tab in state.tabs
    )
    assert tuple(tab.display_name for tab in evidence.decision.tabs) == (
        "A",
        "B",
        "C",
    )
    assert tuple(tab.is_dirty for tab in evidence.decision.tabs) == (
        True,
        True,
        False,
    )
    assert tuple(tab.allowed for tab in evidence.decision.tabs) == (
        (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
        (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
        (),
    )
    assert all(tab.tasks == () for tab in evidence.decision.tabs)
    assert all(tab.lifecycle_dependency is None for tab in evidence.decision.tabs)
    assert tuple(tab.session_id for tab in evidence.decision.tabs) == tuple(
        tab.session_id for tab in state.tabs
    )
    assert tuple(tab.runtime_id for tab in evidence.decision.tabs) == tuple(
        tab.runtime_id for tab in state.tabs
    )


@pytest.mark.parametrize(
    ("save_as", "expected_kind"),
    (
        (False, WorkspaceOperationKind.SAVE_PROJECT),
        (True, WorkspaceOperationKind.SAVE_PROJECT_AS),
    ),
)
def test_exit_owner_builder_correlates_blocked_existing_save_exactly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    save_as: bool,
    expected_kind: WorkspaceOperationKind,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    assert new_project(
        workspace,
        (tmp_path / "existing-save.movix").resolve(),
        "A",
    ).status is WorkspaceLifecycleResultStatus.COMMITTED
    assert new_project(
        workspace,
        (tmp_path / "existing-save-b.movix").resolve(),
        "B",
    ).status is WorkspaceLifecycleResultStatus.COMMITTED
    before_edit = workspace.observe()
    edit_settings(workspace, before_edit.tabs[0], width=1_711)
    edit_settings(workspace, before_edit.tabs[1], width=1_712)
    tab = workspace.observe().tabs[0]
    entered = Event()
    release = Event()
    real_publish = storage.publish_prepared

    def blocking_publish(plan):
        entered.set()
        assert release.wait(5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "publish_prepared", blocking_publish)

    def run_save():
        if save_as:
            return workspace.save_project_as(
                SaveWorkspaceProjectAsRequest(
                    tab.tab_id,
                    tab.session_id,
                    (tmp_path / "existing-save-as.movix").resolve(),
                    False,
                    tab.tab_revision,
                    tab.session_revision,
                    tab.project_revision,
                )
            )
        return workspace.save_project(
            SaveWorkspaceProjectRequest(
                tab.tab_id,
                tab.session_id,
                tab.tab_revision,
                tab.session_revision,
                tab.project_revision,
            )
        )

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(run_save)
        assert entered.wait(5)
        evidence = workspace._build_exit_aggregate_evidence(
            operation_id="exit-while-save"
        )
        assert evidence is not None
        observed = evidence.decision.tabs[0]
        dependency = observed.lifecycle_dependency
        assert dependency is not None
        assert dependency.operation_kind is expected_kind
        assert dependency.status is ProjectSessionStatus.SAVING
        assert dependency.owner_operation_id == workspace._lifecycle_operations[
            tab.tab_id
        ].operation_id
        assert observed.allowed == ()
        before_switch = workspace.observe()
        switch_target = next(
            candidate.tab_id
            for candidate in before_switch.tabs
            if candidate.tab_id != before_switch.current_tab_id
        )
        switched = workspace.switch_current_tab(
            SwitchCurrentTabRequest(
                switch_target,
                before_switch.workspace_revision,
            )
        )
        assert switched.status is WorkspaceLifecycleResultStatus.COMMITTED
        after_switch = workspace._build_exit_aggregate_evidence(
            operation_id="exit-after-current-switch"
        )
        assert after_switch is not None
        assert after_switch.decision.tabs[0] == observed
        release.set()
        result = future.result(timeout=5)

    assert result.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert tab.tab_id not in workspace._lifecycle_operations
    after_terminal = workspace._build_exit_aggregate_evidence(
        operation_id="exit-after-save"
    )
    assert after_terminal is not None
    saved_tab, untouched_tab = after_terminal.decision.tabs
    assert not saved_tab.is_dirty
    assert saved_tab.lifecycle_dependency is None
    assert saved_tab.allowed == ()
    assert saved_tab.path == (
        (tmp_path / "existing-save-as.movix").resolve()
        if save_as
        else (tmp_path / "existing-save.movix").resolve()
    )
    assert untouched_tab.is_dirty
    assert untouched_tab.allowed == (
        ExitTabDecision.SAVE,
        ExitTabDecision.DISCARD,
    )


def test_exit_owner_builder_tracks_close_preparing_and_closing_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    assert new_project(
        workspace,
        (tmp_path / "existing-close.movix").resolve(),
        "Close Owner",
    ).status is WorkspaceLifecycleResultStatus.COMMITTED
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_721)
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.status is WorkspaceLifecycleResultStatus.PENDING

    preparing = workspace._build_exit_aggregate_evidence(
        operation_id="exit-while-close-preparing"
    )
    assert preparing is not None
    preparing_dependency = preparing.decision.tabs[0].lifecycle_dependency
    assert preparing_dependency is not None
    assert preparing_dependency.operation_kind is WorkspaceOperationKind.CLOSE_TAB
    assert preparing_dependency.status is ProjectSessionStatus.CLOSE_PREPARING
    assert preparing_dependency.owner_operation_id == pending.operation_id

    entered = Event()
    release = Event()
    real_terminal = workspace._commit_accepted_close

    def blocking_terminal(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return real_terminal(*args, **kwargs)

    monkeypatch.setattr(workspace, "_commit_accepted_close", blocking_terminal)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                pending.continuation,
                dirty_decision=ExitTabDecision.DISCARD,
            ),
        )
        assert entered.wait(5)
        closing = workspace._build_exit_aggregate_evidence(
            operation_id="exit-while-closing"
        )
        assert closing is not None
        closing_dependency = closing.decision.tabs[0].lifecycle_dependency
        assert closing_dependency is not None
        assert closing_dependency.status is ProjectSessionStatus.CLOSING
        assert closing_dependency.owner_operation_id == pending.operation_id
        release.set()
        committed = future.result(timeout=5)

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert workspace._lifecycle_operations == {}


def test_exit_owner_builder_uses_only_lightweight_owner_observation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    assert new_project(
        workspace,
        (tmp_path / "lightweight-exit.movix").resolve(),
        "Lightweight",
    ).status is WorkspaceLifecycleResultStatus.COMMITTED
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_731)
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("Exit owner builder must not call external capability")

    monkeypatch.setattr(type(session), "observe", forbidden)
    monkeypatch.setattr(workspace._storage, "prepare_publication", forbidden)
    monkeypatch.setattr(workspace._storage, "publish_prepared", forbidden)
    monkeypatch.setattr(type(session), "_prepare_close", forbidden)
    monkeypatch.setattr(type(session), "_commit_close", forbidden)

    evidence = workspace._build_exit_aggregate_evidence(
        operation_id="exit-lightweight-observation"
    )

    assert evidence is not None
    assert evidence.decision.tabs[0].is_dirty
    assert evidence.decision.tabs[0].tasks == ()


def test_save_admission_is_one_workspace_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    assert new_project(
        workspace,
        (tmp_path / "atomic-save-admission.movix").resolve(),
        "Atomic Admission",
    ).status is WorkspaceLifecycleResultStatus.COMMITTED
    initial = workspace.observe()
    edit_settings(workspace, initial.tabs[0], width=1_741)
    before = workspace.observe()
    tab = before.tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    admission_entered = Event()
    release_admission = Event()
    storage_entered = Event()
    release_storage = Event()
    observer_attempted = Event()
    session_type = type(session)
    real_admit = session_type._admit_frozen_save
    real_prepare = storage.prepare_publication

    def blocking_admit(exact_session, candidate):
        admitted = real_admit(exact_session, candidate)
        if exact_session is session:
            admission_entered.set()
            assert release_admission.wait(5)
        return admitted

    def blocking_prepare(request):
        assert not workspace._lock._is_owned()
        storage_entered.set()
        assert release_storage.wait(5)
        return real_prepare(request)

    def observe_workspace():
        observer_attempted.set()
        return workspace.observe()

    monkeypatch.setattr(session_type, "_admit_frozen_save", blocking_admit)
    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    request = SaveWorkspaceProjectRequest(
        tab.tab_id,
        tab.session_id,
        tab.tab_revision,
        tab.session_revision,
        tab.project_revision,
    )

    with ThreadPoolExecutor(max_workers=2) as pool:
        save_future = pool.submit(workspace.save_project, request)
        try:
            assert admission_entered.wait(5)
            observer_future = pool.submit(observe_workspace)
            assert observer_attempted.wait(5)
            assert not observer_future.done()
            release_admission.set()
            assert storage_entered.wait(5)
            saving = observer_future.result(timeout=5)
            saving_tab = saving.tabs[0]
            correlation = workspace._lifecycle_operations[tab.tab_id]
            assert saving_tab.status is ProjectTabStatus.SAVING
            assert saving_tab.operation_id == correlation.operation_id
            assert correlation.operation_kind is WorkspaceOperationKind.SAVE_PROJECT
            assert saving_tab.tab_revision == tab.tab_revision + 1
            assert saving.workspace_revision == before.workspace_revision + 1
        finally:
            release_admission.set()
            release_storage.set()
        committed = save_future.result(timeout=5)

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED


@pytest.mark.parametrize(
    ("case", "save_as", "not_published", "prepare_error"),
    (
        ("save_success", False, False, False),
        ("save_not_published", False, True, False),
        ("save_prepare_error", False, False, True),
        ("save_as_success", True, False, False),
    ),
)
def test_save_terminal_is_one_workspace_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    save_as: bool,
    not_published: bool,
    prepare_error: bool,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    source = (tmp_path / f"atomic-{case}.movix").resolve()
    target = (tmp_path / f"atomic-{case}-target.movix").resolve()
    assert new_project(workspace, source, "Atomic Terminal").status is (
        WorkspaceLifecycleResultStatus.COMMITTED
    )
    initial = workspace.observe()
    edit_settings(workspace, initial.tabs[0], width=1_751)
    before = workspace.observe()
    tab = before.tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    real_discard = storage.discard_prepared

    def checked_discard(plan):
        assert not workspace._lock._is_owned()
        return real_discard(plan)

    monkeypatch.setattr(storage, "discard_prepared", checked_discard)
    if not_published:
        storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    if prepare_error:

        def fail_prepare(request):
            assert not workspace._lock._is_owned()
            raise ProjectStorageError(
                ProjectStorageErrorCode.PERMISSION_DENIED,
                "simulated Save prepare failure",
                ProjectStoragePhase.TEMP_CREATE,
                request.operation_id,
                request.target,
            )

        monkeypatch.setattr(storage, "prepare_publication", fail_prepare)
    terminal_entered = Event()
    release_terminal = Event()
    observer_attempted = Event()
    exit_attempted = Event()
    session_type = type(session)
    if save_as:
        real_terminal = session_type._commit_save_as_state

        def blocking_terminal(exact_session, prepared):
            completion = real_terminal(exact_session, prepared)
            if exact_session is session:
                terminal_entered.set()
                assert release_terminal.wait(5)
            return completion

        monkeypatch.setattr(
            session_type,
            "_commit_save_as_state",
            blocking_terminal,
        )
    else:
        real_terminal = session_type._complete_save_state

        def blocking_terminal(exact_session, prepared, **kwargs):
            completion = real_terminal(exact_session, prepared, **kwargs)
            if exact_session is session:
                terminal_entered.set()
                assert release_terminal.wait(5)
            return completion

        monkeypatch.setattr(
            session_type,
            "_complete_save_state",
            blocking_terminal,
        )

    def run_save():
        if save_as:
            return workspace.save_project_as(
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
        return workspace.save_project(
            SaveWorkspaceProjectRequest(
                tab.tab_id,
                tab.session_id,
                tab.tab_revision,
                tab.session_revision,
                tab.project_revision,
            )
        )

    def observe_workspace():
        observer_attempted.set()
        return workspace.observe()

    def build_exit_evidence():
        exit_attempted.set()
        return workspace._build_exit_aggregate_evidence(
            operation_id=f"exit-during-{case}"
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        save_future = pool.submit(run_save)
        try:
            assert terminal_entered.wait(5)
            observer_future = pool.submit(observe_workspace)
            exit_future = pool.submit(build_exit_evidence)
            assert observer_attempted.wait(5)
            assert exit_attempted.wait(5)
            assert not observer_future.done()
            assert not exit_future.done()
        finally:
            release_terminal.set()
        result = save_future.result(timeout=5)
        after = observer_future.result(timeout=5)
        exit_evidence = exit_future.result(timeout=5)

    after_tab = after.tabs[0]
    assert after_tab.status is ProjectTabStatus.READY
    assert after_tab.operation_id is None
    assert after_tab.tab_revision == tab.tab_revision + 2
    assert after.workspace_revision == before.workspace_revision + 2
    assert workspace._lifecycle_operations == {}
    if not_published or prepare_error:
        assert result.status is WorkspaceLifecycleResultStatus.REJECTED
        assert isinstance(result.error, ProjectStorageError)
        assert result.project_session_result is not None
        assert result.project_session_result.error == result.error
        assert after_tab.is_dirty
        assert after_tab.has_attention
        assert exit_evidence is not None
        assert exit_evidence.decision.tabs[0].is_dirty
        assert exit_evidence.decision.tabs[0].lifecycle_dependency is None
    else:
        assert result.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert not after_tab.is_dirty
        assert not after_tab.has_attention
        assert exit_evidence is None
    assert after_tab.path == (target if save_as else source)


@pytest.mark.parametrize("same_path_save_as", (False, True))
def test_save_clone_snapshot_and_storage_stay_outside_workspace_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    same_path_save_as: bool,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    target = (tmp_path / "save-lock-boundary.movix").resolve()
    assert new_project(workspace, target, "Lock Boundary").status is (
        WorkspaceLifecycleResultStatus.COMMITTED
    )
    initial = workspace.observe()
    edit_settings(workspace, initial.tabs[0], width=1_761)
    tab = workspace.observe().tabs[0]
    original_identity_factory = workspace._identity_factory
    generated_prefixes: list[str] = []

    def counting_identity(prefix):
        generated_prefixes.append(prefix)
        return original_identity_factory(prefix)

    workspace._identity_factory = counting_identity

    def assert_unlocked(callable_):
        def checked(*args, **kwargs):
            assert not workspace._lock._is_owned()
            return callable_(*args, **kwargs)

        return checked

    monkeypatch.setattr(
        project_session_module,
        "clone_target_project",
        assert_unlocked(project_session_module.clone_target_project),
    )
    monkeypatch.setattr(
        project_session_module,
        "create_project_semantic_snapshot",
        assert_unlocked(project_session_module.create_project_semantic_snapshot),
    )
    monkeypatch.setattr(
        storage,
        "prepare_publication",
        assert_unlocked(storage.prepare_publication),
    )
    monkeypatch.setattr(
        storage,
        "publish_prepared",
        assert_unlocked(storage.publish_prepared),
    )
    monkeypatch.setattr(
        storage,
        "discard_prepared",
        assert_unlocked(storage.discard_prepared),
    )

    if same_path_save_as:
        result = workspace.save_project_as(
            SaveWorkspaceProjectAsRequest(
                tab.tab_id,
                tab.session_id,
                target,
                True,
                tab.tab_revision,
                tab.session_revision,
                tab.project_revision,
            )
        )
        assert "save-as" not in generated_prefixes
    else:
        result = workspace.save_project(
            SaveWorkspaceProjectRequest(
                tab.tab_id,
                tab.session_id,
                tab.tab_revision,
                tab.session_revision,
                tab.project_revision,
            )
        )

    assert result.status is WorkspaceLifecycleResultStatus.COMMITTED


def test_exit_lifecycle_enum_names_and_values_are_closed() -> None:
    assert WorkspaceOperationErrorCode.EXIT_PLAN_INVALID.value == (
        "workspace_exit_plan_invalid"
    )
    assert WorkspaceLifecycleContinuationKind.EXIT_APPLICATION.value == (
        "exit_application"
    )
    assert [(value.name, value.value) for value in ExitLifecycleDependencyAction] == [
        ("WAIT", "wait")
    ]
    assert [(value.name, value.value) for value in ExitTaskKind] == [
        ("EXPORT", "export"),
        ("AI", "ai"),
        ("MEDIA", "media"),
    ]
    assert [(value.name, value.value) for value in ExitTaskPhase] == [
        ("QUEUED", "queued"),
        ("RUNNING", "running"),
        ("CANCELLATION_REQUESTED", "cancellation_requested"),
        ("CANDIDATE_READY", "candidate_ready"),
        ("APPLYING", "applying"),
        ("COMMITTING", "committing"),
    ]
    assert [(value.name, value.value) for value in ExitTaskAction] == [
        ("WAIT", "wait"),
        ("CANCEL", "cancel"),
        ("ABANDON", "abandon"),
    ]


@pytest.mark.parametrize(
    ("operation_kind", "status"),
    (
        (WorkspaceOperationKind.SAVE_PROJECT, ProjectSessionStatus.SAVING),
        (WorkspaceOperationKind.SAVE_PROJECT_AS, ProjectSessionStatus.SAVING),
        (
            WorkspaceOperationKind.CLOSE_TAB,
            ProjectSessionStatus.CLOSE_PREPARING,
        ),
        (WorkspaceOperationKind.CLOSE_TAB, ProjectSessionStatus.CLOSING),
    ),
)
def test_exit_lifecycle_dependency_accepts_only_contract_pairs(
    operation_kind: WorkspaceOperationKind,
    status: ProjectSessionStatus,
) -> None:
    observation = exit_lifecycle_dependency(
        operation_kind=operation_kind,
        status=status,
    )

    assert observation.allowed == (ExitLifecycleDependencyAction.WAIT,)


@pytest.mark.parametrize(
    ("overrides", "expected_exception"),
    (
        ({"owner_operation_id": "   "}, ValueError),
        ({"operation_kind": "save_project"}, TypeError),
        ({"status": "saving"}, TypeError),
        (
            {
                "operation_kind": WorkspaceOperationKind.OPEN_PROJECT,
                "status": ProjectSessionStatus.SAVING,
            },
            ValueError,
        ),
        ({"display_label": " Saving"}, ValueError),
        ({"wait_summary": ""}, ValueError),
        ({"allowed": [ExitLifecycleDependencyAction.WAIT]}, TypeError),
        ({"allowed": ()}, ValueError),
    ),
)
def test_exit_lifecycle_dependency_rejects_invalid_shape(
    overrides: dict[str, object], expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        exit_lifecycle_dependency(**overrides)


@pytest.mark.parametrize(
    ("kind", "phase", "allowed"),
    (
        (ExitTaskKind.EXPORT, ExitTaskPhase.RUNNING, (ExitTaskAction.WAIT,)),
        (
            ExitTaskKind.EXPORT,
            ExitTaskPhase.RUNNING,
            (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        ),
        (
            ExitTaskKind.EXPORT,
            ExitTaskPhase.CANCELLATION_REQUESTED,
            (ExitTaskAction.WAIT,),
        ),
        (ExitTaskKind.EXPORT, ExitTaskPhase.COMMITTING, (ExitTaskAction.WAIT,)),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.QUEUED,
            (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        ),
        (ExitTaskKind.AI, ExitTaskPhase.QUEUED, (ExitTaskAction.WAIT,)),
        (ExitTaskKind.AI, ExitTaskPhase.RUNNING, (ExitTaskAction.WAIT,)),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.RUNNING,
            (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        ),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.RUNNING,
            (ExitTaskAction.WAIT, ExitTaskAction.ABANDON),
        ),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.CANCELLATION_REQUESTED,
            (ExitTaskAction.WAIT,),
        ),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.CANCELLATION_REQUESTED,
            (ExitTaskAction.WAIT, ExitTaskAction.ABANDON),
        ),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.CANDIDATE_READY,
            (ExitTaskAction.ABANDON,),
        ),
        (ExitTaskKind.AI, ExitTaskPhase.APPLYING, (ExitTaskAction.WAIT,)),
        (ExitTaskKind.MEDIA, ExitTaskPhase.QUEUED, (ExitTaskAction.WAIT,)),
        (
            ExitTaskKind.MEDIA,
            ExitTaskPhase.QUEUED,
            (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        ),
        (
            ExitTaskKind.MEDIA,
            ExitTaskPhase.RUNNING,
            (ExitTaskAction.WAIT, ExitTaskAction.ABANDON),
        ),
        (
            ExitTaskKind.MEDIA,
            ExitTaskPhase.CANCELLATION_REQUESTED,
            (ExitTaskAction.WAIT,),
        ),
        (
            ExitTaskKind.MEDIA,
            ExitTaskPhase.CANCELLATION_REQUESTED,
            (ExitTaskAction.WAIT, ExitTaskAction.ABANDON),
        ),
    ),
)
def test_exit_task_observation_accepts_contract_action_matrix(
    kind: ExitTaskKind,
    phase: ExitTaskPhase,
    allowed: tuple[ExitTaskAction, ...],
) -> None:
    observation = exit_task_observation(
        kind=kind,
        phase=phase,
        allowed=allowed,
        action_summaries=exit_action_summaries(allowed),
    )

    assert observation.allowed == allowed


@pytest.mark.parametrize(
    ("kind", "phase", "allowed"),
    (
        (ExitTaskKind.EXPORT, ExitTaskPhase.QUEUED, (ExitTaskAction.WAIT,)),
        (
            ExitTaskKind.EXPORT,
            ExitTaskPhase.COMMITTING,
            (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        ),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.CANDIDATE_READY,
            (ExitTaskAction.WAIT,),
        ),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.APPLYING,
            (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        ),
        (
            ExitTaskKind.AI,
            ExitTaskPhase.CANCELLATION_REQUESTED,
            (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        ),
        (ExitTaskKind.MEDIA, ExitTaskPhase.COMMITTING, (ExitTaskAction.WAIT,)),
    ),
)
def test_exit_task_observation_rejects_invalid_action_matrix(
    kind: ExitTaskKind,
    phase: ExitTaskPhase,
    allowed: tuple[ExitTaskAction, ...],
) -> None:
    with pytest.raises(ValueError):
        exit_task_observation(
            kind=kind,
            phase=phase,
            allowed=allowed,
            action_summaries=exit_action_summaries(allowed),
        )


@pytest.mark.parametrize(
    ("overrides", "expected_exception"),
    (
        ({"task_observation_id": 7}, TypeError),
        ({"kind": "export"}, TypeError),
        ({"phase": "running"}, TypeError),
        ({"display_label": ""}, ValueError),
        ({"phase_label": "Running "}, ValueError),
        ({"allowed": [ExitTaskAction.WAIT]}, TypeError),
        ({"allowed": ()}, ValueError),
        ({"allowed": (ExitTaskAction.WAIT, ExitTaskAction.WAIT)}, ValueError),
        (
            {"allowed": (ExitTaskAction.CANCEL, ExitTaskAction.WAIT)},
            ValueError,
        ),
        ({"allowed": ("wait",)}, TypeError),
        ({"action_summaries": [(ExitTaskAction.WAIT, "Wait")]}, TypeError),
        ({"action_summaries": ()}, ValueError),
        ({"action_summaries": ((ExitTaskAction.CANCEL, "Cancel"),)}, ValueError),
        (
            {"action_summaries": ((ExitTaskAction.WAIT, " Wait"),)},
            ValueError,
        ),
    ),
)
def test_exit_task_observation_rejects_invalid_shape(
    overrides: dict[str, object], expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        exit_task_observation(**overrides)


@pytest.mark.parametrize("case", ("dirty", "clean", "dependency"))
def test_exit_tab_observation_accepts_dirty_dependency_matrix(
    tmp_path: Path, case: str
) -> None:
    cases = {
        "dirty": {},
        "clean": {"is_dirty": False, "allowed": ()},
        "dependency": {
            "lifecycle_dependency": exit_lifecycle_dependency(),
            "allowed": (),
        },
    }

    tab = exit_tab_observation(tmp_path, **cases[case])

    assert isinstance(tab, ExitTabObservation)


@pytest.mark.parametrize(
    ("field_name", "value", "expected_exception"),
    (
        ("tab_id", "   ", ValueError),
        ("session_id", 7, TypeError),
        ("runtime_id", "", ValueError),
        ("expected_tab_revision", True, ValueError),
        ("expected_session_revision", -1, ValueError),
        ("expected_runtime_revision", "1", ValueError),
        ("expected_runtime_generation", 1.0, ValueError),
        ("display_name", " Exit", ValueError),
        ("path", "exit.movix", TypeError),
        ("is_dirty", 1, TypeError),
        ("semantic_sha256", "B" * 64, ValueError),
        ("has_attention", 0, TypeError),
        ("allowed", [ExitTabDecision.SAVE], TypeError),
        ("lifecycle_dependency", object(), TypeError),
        ("tasks", [], TypeError),
        ("tasks", (object(),), TypeError),
    ),
)
def test_exit_tab_observation_rejects_invalid_fields(
    tmp_path: Path,
    field_name: str,
    value: object,
    expected_exception: type[Exception],
) -> None:
    with pytest.raises(expected_exception):
        exit_tab_observation(tmp_path, **{field_name: value})


def test_exit_tab_observation_rejects_duplicate_task_identity(tmp_path: Path) -> None:
    task = exit_task_observation()

    with pytest.raises(ValueError):
        exit_tab_observation(tmp_path, tasks=(task, task))


@pytest.mark.parametrize(
    "overrides",
    (
        {"is_dirty": False},
        {"allowed": ()},
        {
            "lifecycle_dependency": exit_lifecycle_dependency(),
            "allowed": (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
        },
    ),
)
def test_exit_tab_observation_rejects_wrong_allowed_matrix(
    tmp_path: Path, overrides: dict[str, object]
) -> None:
    with pytest.raises(ValueError):
        exit_tab_observation(tmp_path, **overrides)


def test_exit_aggregate_decision_accepts_minimum_dirty_tab(tmp_path: Path) -> None:
    decision = exit_aggregate_decision(tmp_path)

    assert decision.tabs[0].tab_id == "exit-tab-id"


@pytest.mark.parametrize("field_name", ("tab_id", "session_id", "runtime_id"))
def test_exit_aggregate_decision_rejects_duplicate_tab_correlation(
    tmp_path: Path, field_name: str
) -> None:
    first = exit_tab_observation(tmp_path)
    second_values = {
        "tab_id": "other-tab-id",
        "session_id": "other-session-id",
        "runtime_id": "other-runtime-id",
        "path": (tmp_path / "other.movix").resolve(),
    }
    second_values[field_name] = getattr(first, field_name)
    second = exit_tab_observation(tmp_path, **second_values)

    with pytest.raises(ValueError):
        exit_aggregate_decision(tmp_path, tabs=(first, second))


def test_exit_aggregate_decision_rejects_global_duplicate_task(tmp_path: Path) -> None:
    task = exit_task_observation()
    first = exit_tab_observation(tmp_path, tasks=(task,))
    second = exit_tab_observation(
        tmp_path,
        tab_id="other-tab-id",
        session_id="other-session-id",
        runtime_id="other-runtime-id",
        path=(tmp_path / "other.movix").resolve(),
        tasks=(task,),
    )

    with pytest.raises(ValueError):
        exit_aggregate_decision(tmp_path, tabs=(first, second))


def test_exit_aggregate_decision_rejects_dependency_owned_by_exit(
    tmp_path: Path,
) -> None:
    dependency = exit_lifecycle_dependency(
        owner_operation_id="exit-operation-id"
    )
    tab = exit_tab_observation(
        tmp_path,
        lifecycle_dependency=dependency,
        allowed=(),
    )

    with pytest.raises(ValueError):
        exit_aggregate_decision(tmp_path, tabs=(tab,))


@pytest.mark.parametrize(
    ("overrides", "expected_exception"),
    (
        ({"decision_id": ""}, ValueError),
        ({"operation_id": 7}, TypeError),
        ({"workspace_id": "   "}, ValueError),
        ({"tabs": []}, TypeError),
        ({"tabs": ()}, ValueError),
        ({"tabs": (object(),)}, TypeError),
    ),
)
def test_exit_aggregate_decision_rejects_invalid_shape(
    tmp_path: Path,
    overrides: dict[str, object],
    expected_exception: type[Exception],
) -> None:
    with pytest.raises(expected_exception):
        exit_aggregate_decision(tmp_path, **overrides)


def test_exit_aggregate_decision_rejects_all_clean_idle_tabs(tmp_path: Path) -> None:
    clean = exit_tab_observation(tmp_path, is_dirty=False, allowed=())

    with pytest.raises(ValueError):
        exit_aggregate_decision(tmp_path, tabs=(clean,))


def test_exit_plan_items_accept_minimum_valid_construction() -> None:
    tab = ExitTabPlanItem("tab-id", "session-id", ExitTabDecision.DISCARD)
    lifecycle = ExitLifecycleDependencyPlanItem(
        "tab-id",
        "session-id",
        "owner-operation-id",
        ExitLifecycleDependencyAction.WAIT,
    )
    task = ExitTaskPlanItem(
        "tab-id",
        "runtime-id",
        "task-observation-id",
        ExitTaskAction.ABANDON,
    )

    assert tab.decision is ExitTabDecision.DISCARD
    assert lifecycle.action is ExitLifecycleDependencyAction.WAIT
    assert task.action is ExitTaskAction.ABANDON


@pytest.mark.parametrize(
    "constructor",
    (
        lambda: ExitTabPlanItem("", "session-id", ExitTabDecision.SAVE),
        lambda: ExitTabPlanItem("tab-id", "session-id", "save"),
        lambda: ExitLifecycleDependencyPlanItem(
            "tab-id", "session-id", 7, ExitLifecycleDependencyAction.WAIT
        ),
        lambda: ExitLifecycleDependencyPlanItem(
            "tab-id", "session-id", "owner-operation-id", "wait"
        ),
        lambda: ExitTaskPlanItem(
            "tab-id", "runtime-id", "", ExitTaskAction.WAIT
        ),
        lambda: ExitTaskPlanItem(
            "tab-id", "runtime-id", "task-observation-id", "wait"
        ),
    ),
)
def test_exit_plan_items_reject_invalid_type_or_identity(constructor) -> None:
    with pytest.raises((TypeError, ValueError)):
        constructor()


@pytest.mark.parametrize(
    "field_name",
    ("tab_items", "lifecycle_items", "task_items"),
)
def test_exit_workspace_plan_requires_tuple_items(field_name: str) -> None:
    with pytest.raises(TypeError):
        exit_workspace_plan(**{field_name: []})


@pytest.mark.parametrize(
    ("field_name", "value", "expected_exception"),
    (
        ("workspace_id", "", ValueError),
        ("operation_id", 7, TypeError),
        ("decision_id", "   ", ValueError),
        ("tab_items", (object(),), TypeError),
        ("lifecycle_items", (object(),), TypeError),
        ("task_items", (object(),), TypeError),
    ),
)
def test_exit_workspace_plan_rejects_invalid_identity_or_item_type(
    field_name: str,
    value: object,
    expected_exception: type[Exception],
) -> None:
    with pytest.raises(expected_exception):
        exit_workspace_plan(**{field_name: value})


@pytest.mark.parametrize(
    ("field_name", "item"),
    (
        (
            "tab_items",
            ExitTabPlanItem("tab-id", "session-id", ExitTabDecision.SAVE),
        ),
        (
            "lifecycle_items",
            ExitLifecycleDependencyPlanItem(
                "tab-id",
                "session-id",
                "owner-operation-id",
                ExitLifecycleDependencyAction.WAIT,
            ),
        ),
        (
            "task_items",
            ExitTaskPlanItem(
                "tab-id",
                "runtime-id",
                "task-observation-id",
                ExitTaskAction.WAIT,
            ),
        ),
    ),
)
def test_exit_workspace_plan_rejects_duplicate_item_key(
    field_name: str, item: object
) -> None:
    with pytest.raises(ValueError):
        exit_workspace_plan(**{field_name: (item, item)})


def invalid_exit_gate_plan(exit_plan_gate_parts, case: str) -> ExitWorkspacePlan:
    plan = exit_plan_gate_parts["plan"]
    tabs = exit_plan_gate_parts["tabs"]
    tab_items = plan.tab_items
    lifecycle_items = plan.lifecycle_items
    task_items = plan.task_items
    if case == "tab_missing":
        return replace(plan, tab_items=tab_items[:-1])
    if case == "tab_duplicate":
        return forge_exit_plan_items(
            plan,
            "tab_items",
            (tab_items[0], tab_items[0], tab_items[1]),
        )
    if case == "tab_extra":
        return replace(
            plan,
            tab_items=tab_items
            + (
                ExitTabPlanItem(
                    "extra-tab",
                    "extra-session",
                    ExitTabDecision.SAVE,
                ),
            ),
        )
    if case == "tab_cross_session":
        return replace(
            plan,
            tab_items=(
                ExitTabPlanItem(
                    tab_items[0].tab_id,
                    tab_items[1].session_id,
                    tab_items[0].decision,
                ),
                ExitTabPlanItem(
                    tab_items[1].tab_id,
                    tab_items[0].session_id,
                    tab_items[1].decision,
                ),
            ),
        )
    if case == "lifecycle_missing":
        return replace(plan, lifecycle_items=lifecycle_items[:-1])
    if case == "lifecycle_duplicate":
        return forge_exit_plan_items(
            plan,
            "lifecycle_items",
            (lifecycle_items[0], lifecycle_items[0], lifecycle_items[1]),
        )
    if case == "lifecycle_extra":
        return replace(
            plan,
            lifecycle_items=lifecycle_items
            + (
                ExitLifecycleDependencyPlanItem(
                    "extra-tab",
                    "extra-session",
                    "extra-owner-operation",
                    ExitLifecycleDependencyAction.WAIT,
                ),
            ),
        )
    if case == "lifecycle_wrong_tab":
        bad = replace(lifecycle_items[0], tab_id=tabs[0].tab_id)
        return replace(plan, lifecycle_items=(bad, lifecycle_items[1]))
    if case == "lifecycle_wrong_session":
        bad = replace(lifecycle_items[0], session_id=tabs[0].session_id)
        return replace(plan, lifecycle_items=(bad, lifecycle_items[1]))
    if case == "lifecycle_wrong_owner":
        bad = replace(
            lifecycle_items[0],
            owner_operation_id="other-owner-operation",
        )
        return replace(plan, lifecycle_items=(bad, lifecycle_items[1]))
    if case == "lifecycle_wrong_action":
        bad = replace(lifecycle_items[0])
        object.__setattr__(bad, "action", ExitTaskAction.CANCEL)
        return replace(plan, lifecycle_items=(bad, lifecycle_items[1]))
    if case == "task_missing":
        return replace(plan, task_items=task_items[:-1])
    if case == "task_duplicate":
        return forge_exit_plan_items(
            plan,
            "task_items",
            (task_items[0], task_items[0], task_items[1]),
        )
    if case == "task_extra":
        return replace(
            plan,
            task_items=task_items
            + (
                ExitTaskPlanItem(
                    "extra-tab",
                    "extra-runtime",
                    "extra-task",
                    ExitTaskAction.WAIT,
                ),
            ),
        )
    if case == "task_wrong_tab":
        bad = replace(task_items[0], tab_id=tabs[0].tab_id)
        return replace(plan, task_items=(bad, task_items[1]))
    if case == "task_wrong_runtime":
        bad = replace(task_items[0], runtime_id=tabs[0].runtime_id)
        return replace(plan, task_items=(bad, task_items[1]))
    if case == "task_wrong_observation":
        bad = replace(task_items[0], task_observation_id="other-task")
        return replace(plan, task_items=(bad, task_items[1]))
    if case == "task_wrong_action":
        bad = replace(task_items[0], action=ExitTaskAction.WAIT)
        return replace(plan, task_items=(bad, task_items[1]))
    raise AssertionError(f"unknown invalid Exit plan case: {case}")


def test_exit_plan_gate_registers_exact_frozen_owner_evidence(
    real_exit_plan_gate_parts,
) -> None:
    parts = real_exit_plan_gate_parts
    workspace = parts["workspace"]
    pending = parts["pending"]

    assert pending.decision is parts["decision"]
    assert pending.continuation is parts["continuation"]
    assert tuple(frozen.observation for frozen in pending.frozen_tabs) == (
        parts["decision"].tabs
    )
    assert all(
        frozen.tab is tab and frozen.session is tab.session
        for frozen, tab in zip(
            pending.frozen_tabs,
            workspace._tabs,
            strict=True,
        )
    )
    assert pending.claim_state is workspace_module._PendingExitClaimState.AVAILABLE
    assert pending.claimed is None
    assert workspace._revision == parts["revision_before_registration"] + 1

    state = workspace.observe()
    switch_target = next(
        tab.tab_id for tab in state.tabs if tab.tab_id != state.current_tab_id
    )
    switched = workspace.switch_current_tab(
        SwitchCurrentTabRequest(switch_target, state.workspace_revision)
    )
    assert switched.status is WorkspaceLifecycleResultStatus.COMMITTED
    before_claim = workspace._revision
    claimed, error = workspace._claim_pending_exit_plan(
        parts["continuation"],
        parts["plan"],
    )
    assert error is None
    assert claimed is not None
    assert tuple(item.tab_id for item in claimed.plan.tab_items) == tuple(
        tab.tab_id for tab in parts["decision"].tabs
    )
    assert workspace._revision == before_claim + 1


def test_exit_plan_normalizer_uses_frozen_business_order_not_caller_order(
    exit_plan_gate_parts,
) -> None:
    parts = exit_plan_gate_parts
    decision = parts["decision"]
    normalized, reason = workspace_module._normalize_exit_plan(
        decision,
        parts["plan"],
    )

    assert reason == ""
    assert normalized is not None
    assert tuple(item.tab_id for item in normalized.tab_items) == tuple(
        tab.tab_id for tab in decision.tabs[:2]
    )
    assert tuple(item.tab_id for item in normalized.lifecycle_items) == tuple(
        tab.tab_id for tab in decision.tabs[2:4]
    )
    assert tuple(item.task_observation_id for item in normalized.task_items) == (
        "export-task-observation",
        "ai-candidate-observation",
    )


@pytest.mark.parametrize(
    "case",
    (
        "tab_missing",
        "tab_duplicate",
        "tab_extra",
        "tab_cross_session",
        "lifecycle_missing",
        "lifecycle_duplicate",
        "lifecycle_extra",
        "lifecycle_wrong_tab",
        "lifecycle_wrong_session",
        "lifecycle_wrong_owner",
        "lifecycle_wrong_action",
        "task_missing",
        "task_duplicate",
        "task_extra",
        "task_wrong_tab",
        "task_wrong_runtime",
        "task_wrong_observation",
        "task_wrong_action",
    ),
)
def test_exit_plan_gate_rejects_shape_and_allows_corrected_retry(
    exit_plan_gate_parts,
    case: str,
) -> None:
    parts = exit_plan_gate_parts
    invalid = invalid_exit_gate_plan(parts, case)
    claimed, reason = workspace_module._normalize_exit_plan(
        parts["decision"],
        invalid,
    )

    assert claimed is None
    assert reason

    corrected, corrected_reason = workspace_module._normalize_exit_plan(
        parts["decision"],
        parts["plan"],
    )

    assert corrected_reason == ""
    assert corrected is not None


@pytest.mark.parametrize(
    "field_name",
    ("workspace_id", "operation_id", "decision_id"),
)
def test_exit_plan_gate_consumes_top_level_identity_mismatch(
    real_exit_plan_gate_parts,
    field_name: str,
) -> None:
    parts = real_exit_plan_gate_parts
    workspace = parts["workspace"]
    stale = replace(parts["plan"], **{field_name: f"other-{field_name}"})
    before = workspace._revision

    claimed, error = workspace._claim_pending_exit_plan(
        parts["continuation"],
        stale,
    )

    assert claimed is None
    assert error is not None
    assert error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert workspace._revision == before + 1
    assert (
        parts["pending"].claim_state
        is workspace_module._PendingExitClaimState.CONSUMED
    )
    revision_after_stale = workspace._revision
    replay, replay_error = workspace._claim_pending_exit_plan(
        parts["continuation"],
        parts["plan"],
    )
    assert replay is None
    assert replay_error is not None
    assert replay_error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert workspace._revision == revision_after_stale


def test_exit_plan_gate_rejects_cross_operation_token_without_consuming_owner(
    real_exit_plan_gate_parts,
) -> None:
    parts = real_exit_plan_gate_parts
    workspace = parts["workspace"]
    exact = parts["continuation"]
    mismatched = replace(exact, operation_id="other-exit-operation")
    before = workspace._revision

    claimed, error = workspace._claim_pending_exit_plan(
        mismatched,
        parts["plan"],
    )

    assert claimed is None
    assert error is not None
    assert error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(error.details)["reason"] == "continuation_mismatch"
    assert workspace._revision == before
    assert (
        parts["pending"].claim_state
        is workspace_module._PendingExitClaimState.AVAILABLE
    )


def test_exit_plan_gate_rejects_unknown_continuation_without_touching_registry(
    real_exit_plan_gate_parts,
) -> None:
    parts = real_exit_plan_gate_parts
    workspace = parts["workspace"]
    unknown = replace(
        parts["continuation"],
        continuation_id="unknown-exit-continuation",
    )
    before = workspace._revision

    claimed, error = workspace._claim_pending_exit_plan(
        unknown,
        parts["plan"],
    )

    assert claimed is None
    assert error is not None
    assert error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(error.details)["reason"] == "unknown_continuation"
    assert workspace._revision == before
    assert (
        parts["pending"].claim_state
        is workspace_module._PendingExitClaimState.AVAILABLE
    )


@pytest.mark.parametrize("change", ("tab_owner", "runtime_owner"))
def test_exit_plan_gate_consumes_owner_freshness_change(
    real_exit_plan_gate_parts,
    change: str,
) -> None:
    parts = real_exit_plan_gate_parts
    workspace = parts["workspace"]
    if change == "tab_owner":
        workspace._tabs[0].tab_revision += 1
    else:
        workspace._tabs[0].runtime_revision += 1
    before = workspace._revision

    claimed, error = workspace._claim_pending_exit_plan(
        parts["continuation"],
        parts["plan"],
    )

    assert claimed is None
    assert error is not None
    assert error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert workspace._revision == before + 1
    assert (
        parts["pending"].claim_state
        is workspace_module._PendingExitClaimState.CONSUMED
    )


def test_exit_plan_gate_rejects_fresh_observation_after_project_edit(
    real_exit_plan_gate_parts,
) -> None:
    parts = real_exit_plan_gate_parts
    workspace = parts["workspace"]
    old_tab = workspace.observe().tabs[0]
    edit_settings(workspace, old_tab, width=1_911)
    before = workspace._revision

    claimed, error = workspace._claim_pending_exit_plan(
        parts["continuation"],
        parts["plan"],
    )

    assert claimed is None
    assert error is not None
    assert error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert workspace._revision == before + 1
    assert (
        parts["pending"].claim_state
        is workspace_module._PendingExitClaimState.CONSUMED
    )


def test_exit_plan_gate_single_flight_claims_once(
    real_exit_plan_gate_parts,
) -> None:
    parts = real_exit_plan_gate_parts
    workspace = parts["workspace"]
    barrier = Barrier(2)
    before = workspace._revision

    def claim():
        barrier.wait()
        return workspace._claim_pending_exit_plan(
            parts["continuation"],
            parts["plan"],
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = tuple(pool.map(lambda _: claim(), range(2)))

    claimed = tuple(result for result, error in results if result is not None)
    rejected = tuple(error for result, error in results if error is not None)
    assert len(claimed) == 1
    assert len(rejected) == 1
    assert rejected[0].code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(rejected[0].details)["reason"] == "consumed"
    assert workspace._revision == before + 1


@pytest.mark.parametrize("path", ("invalid", "stale", "replay"))
def test_exit_plan_gate_paths_make_no_child_core_or_storage_calls(
    real_exit_plan_gate_parts,
    monkeypatch,
    path: str,
) -> None:
    parts = real_exit_plan_gate_parts
    workspace = parts["workspace"]
    storage = workspace._storage

    def unexpected(*args, **kwargs):
        raise AssertionError("Exit plan gate must not call child/Core/storage")

    session_type = type(workspace._tabs[0].session)
    for method_name in (
        "observe",
        "_prepare_save",
        "_prepare_close_save",
        "_begin_close",
        "_commit_close",
    ):
        monkeypatch.setattr(session_type, method_name, unexpected)
    for method_name in (
        "prepare_publication",
        "publish_prepared",
        "discard_prepared",
    ):
        monkeypatch.setattr(storage, method_name, unexpected)
    monkeypatch.setattr(
        project_session_module,
        "clone_target_project",
        unexpected,
    )
    monkeypatch.setattr(
        project_session_module,
        "create_project_semantic_snapshot",
        unexpected,
    )
    monkeypatch.setattr(
        workspace_module,
        "create_project_semantic_snapshot",
        unexpected,
    )

    if path == "invalid":
        plan = replace(parts["plan"], tab_items=parts["plan"].tab_items[:-1])
    elif path == "stale":
        plan = parts["plan"]
        workspace._tabs[0].runtime_revision += 1
    else:
        plan = parts["plan"]
        first, first_error = workspace._claim_pending_exit_plan(
            parts["continuation"],
            plan,
        )
        assert first is not None
        assert first_error is None

    result, error = workspace._claim_pending_exit_plan(
        parts["continuation"],
        plan,
    )

    assert result is None
    assert error is not None
    assert error.code in (
        WorkspaceOperationErrorCode.EXIT_PLAN_INVALID,
        WorkspaceOperationErrorCode.OPERATION_STALE,
    )


@pytest.mark.parametrize(
    "case",
    (
        "pending_decision_required",
        "pending_child_terminal",
        "no_op_without_inner",
        "no_op_with_inner",
        "committed",
        "cancelled",
        "rejected",
    ),
)
def test_workspace_lifecycle_result_accepts_only_legal_branches(
    case: str, workspace_lifecycle_result_parts
) -> None:
    parts = workspace_lifecycle_result_parts
    cases = {
        "pending_decision_required": {
            "status": WorkspaceLifecycleResultStatus.PENDING,
            "operation_id": parts["operation_id"],
            "pending_kind": WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
            "decision": parts["decision"],
            "continuation": parts["continuation"],
        },
        "pending_child_terminal": {
            "status": WorkspaceLifecycleResultStatus.PENDING,
            "operation_id": parts["operation_id"],
            "pending_kind": WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
        },
        "no_op_without_inner": {},
        "no_op_with_inner": {
            "project_session_result": parts["inner_no_op"],
        },
        "committed": {
            "status": WorkspaceLifecycleResultStatus.COMMITTED,
            "operation_id": parts["operation_id"],
        },
        "cancelled": {
            "status": WorkspaceLifecycleResultStatus.CANCELLED,
            "operation_id": parts["operation_id"],
        },
        "rejected": {
            "status": WorkspaceLifecycleResultStatus.REJECTED,
            "operation_id": parts["operation_id"],
            "error": parts["error"],
        },
    }

    result = workspace_lifecycle_result(parts, **cases[case])

    assert isinstance(result, WorkspaceLifecycleResult)


@pytest.mark.parametrize(
    ("case", "expected_exception"),
    (
        ("pending_without_operation", ValueError),
        ("pending_without_kind", ValueError),
        ("pending_without_decision", ValueError),
        ("pending_without_continuation", ValueError),
        ("pending_decision_with_inner", ValueError),
        ("pending_decision_with_error", ValueError),
        ("decision_operation_mismatch", ValueError),
        ("continuation_operation_mismatch", ValueError),
        ("continuation_decision_mismatch", ValueError),
        ("continuation_kind_mismatch", ValueError),
        ("child_with_decision", ValueError),
        ("child_with_continuation", ValueError),
        ("child_with_inner", ValueError),
        ("child_with_error", ValueError),
        ("non_pending_with_pending_kind", ValueError),
        ("no_op_with_operation", ValueError),
        ("no_op_with_error", ValueError),
        ("committed_with_error", ValueError),
        ("committed_with_decision", ValueError),
        ("cancelled_with_error", ValueError),
        ("cancelled_with_continuation", ValueError),
        ("rejected_without_error", ValueError),
        ("rejected_with_decision", ValueError),
        ("rejected_with_continuation", ValueError),
        ("invalid_status_type", TypeError),
        ("invalid_workspace_state_type", TypeError),
        ("invalid_pending_kind_type", TypeError),
        ("invalid_inner_result_type", TypeError),
        ("invalid_decision_type", TypeError),
        ("invalid_continuation_type", TypeError),
        ("invalid_error_type", TypeError),
        ("invalid_operation_type", TypeError),
        ("empty_operation_identity", ValueError),
        ("no_op_with_committed_inner", ValueError),
    ),
)
def test_workspace_lifecycle_result_rejects_illegal_branches(
    case: str,
    expected_exception: type[Exception],
    workspace_lifecycle_result_parts,
) -> None:
    parts = workspace_lifecycle_result_parts
    decision = parts["decision"]
    continuation = parts["continuation"]
    pending = {
        "status": WorkspaceLifecycleResultStatus.PENDING,
        "operation_id": parts["operation_id"],
        "pending_kind": WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
        "decision": decision,
        "continuation": continuation,
    }
    child = {
        "status": WorkspaceLifecycleResultStatus.PENDING,
        "operation_id": parts["operation_id"],
        "pending_kind": WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
    }
    cases = {
        "pending_without_operation": {**pending, "operation_id": None},
        "pending_without_kind": {**pending, "pending_kind": None},
        "pending_without_decision": {**pending, "decision": None},
        "pending_without_continuation": {**pending, "continuation": None},
        "pending_decision_with_inner": {
            **pending,
            "project_session_result": parts["inner_no_op"],
        },
        "pending_decision_with_error": {**pending, "error": parts["error"]},
        "decision_operation_mismatch": {
            **pending,
            "decision": LegacyMigrationDecision(
                decision.decision_id,
                "other-operation",
                decision.path,
                decision.source_schema,
                decision.required_mode,
                decision.sequence_id,
                decision.timeline_id,
                decision.source_timeline,
            ),
        },
        "continuation_operation_mismatch": {
            **pending,
            "continuation": WorkspaceLifecycleContinuation(
                continuation.continuation_id,
                continuation.kind,
                "other-operation",
                continuation.decision_id,
            ),
        },
        "continuation_decision_mismatch": {
            **pending,
            "continuation": WorkspaceLifecycleContinuation(
                continuation.continuation_id,
                continuation.kind,
                continuation.operation_id,
                "other-decision",
            ),
        },
        "continuation_kind_mismatch": {
            **pending,
            "continuation": WorkspaceLifecycleContinuation(
                continuation.continuation_id,
                WorkspaceLifecycleContinuationKind.CLOSE_DIRTY,
                continuation.operation_id,
                continuation.decision_id,
                None,
                "tab-id",
                "session-id",
                0,
                0,
                "runtime-id",
                0,
                0,
            ),
        },
        "child_with_decision": {**child, "decision": decision},
        "child_with_continuation": {**child, "continuation": continuation},
        "child_with_inner": {
            **child,
            "project_session_result": parts["inner_no_op"],
        },
        "child_with_error": {**child, "error": parts["error"]},
        "non_pending_with_pending_kind": {
            "status": WorkspaceLifecycleResultStatus.COMMITTED,
            "operation_id": parts["operation_id"],
            "pending_kind": WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
        },
        "no_op_with_operation": {"operation_id": parts["operation_id"]},
        "no_op_with_error": {"error": parts["error"]},
        "committed_with_error": {
            "status": WorkspaceLifecycleResultStatus.COMMITTED,
            "operation_id": parts["operation_id"],
            "error": parts["error"],
        },
        "committed_with_decision": {
            "status": WorkspaceLifecycleResultStatus.COMMITTED,
            "operation_id": parts["operation_id"],
            "decision": decision,
        },
        "cancelled_with_error": {
            "status": WorkspaceLifecycleResultStatus.CANCELLED,
            "operation_id": parts["operation_id"],
            "error": parts["error"],
        },
        "cancelled_with_continuation": {
            "status": WorkspaceLifecycleResultStatus.CANCELLED,
            "operation_id": parts["operation_id"],
            "continuation": continuation,
        },
        "rejected_without_error": {
            "status": WorkspaceLifecycleResultStatus.REJECTED,
            "operation_id": parts["operation_id"],
        },
        "rejected_with_decision": {
            "status": WorkspaceLifecycleResultStatus.REJECTED,
            "operation_id": parts["operation_id"],
            "decision": decision,
            "error": parts["error"],
        },
        "rejected_with_continuation": {
            "status": WorkspaceLifecycleResultStatus.REJECTED,
            "operation_id": parts["operation_id"],
            "continuation": continuation,
            "error": parts["error"],
        },
        "invalid_status_type": {"status": "no_op"},
        "invalid_workspace_state_type": {"workspace_state": object()},
        "invalid_pending_kind_type": {
            **pending,
            "pending_kind": "decision_required",
        },
        "invalid_inner_result_type": {"project_session_result": object()},
        "invalid_decision_type": {**pending, "decision": object()},
        "invalid_continuation_type": {**pending, "continuation": object()},
        "invalid_error_type": {
            "status": WorkspaceLifecycleResultStatus.REJECTED,
            "operation_id": parts["operation_id"],
            "error": object(),
        },
        "invalid_operation_type": {"operation_id": 7},
        "empty_operation_identity": {"operation_id": "   "},
        "no_op_with_committed_inner": {
            "project_session_result": parts["inner_committed"],
        },
    }

    with pytest.raises(expected_exception):
        workspace_lifecycle_result(parts, **cases[case])


def test_workspace_lifecycle_result_accepts_exit_decision_and_failure_matrix(
    tmp_path: Path, workspace_lifecycle_result_parts
) -> None:
    parts = workspace_lifecycle_result_parts
    state = parts["state"]
    operation_id = "exit-operation-id"
    decision = exit_aggregate_decision(
        tmp_path,
        workspace_id=state.workspace_id,
        operation_id=operation_id,
    )
    continuation = lifecycle_continuation(
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
        operation_id=operation_id,
        decision_id=decision.decision_id,
        workspace_id=state.workspace_id,
    )
    ordinary = workspace_lifecycle_result(
        parts,
        status=WorkspaceLifecycleResultStatus.PENDING,
        operation_id=operation_id,
        pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
        decision=decision,
        continuation=continuation,
    )
    failure = ProjectSessionError(
        ProjectSessionErrorCode.OPERATION_STALE,
        "Save operation failed",
        "saving",
        "inner-save-operation",
    )
    inner = ProjectSessionOperationResult(
        ProjectSessionOperationStatus.REJECTED,
        "inner-save-operation",
        parts["inner_committed"].session_id,
        parts["inner_committed"].observation,
        failure,
    )
    failed_without_inner = workspace_lifecycle_result(
        parts,
        status=WorkspaceLifecycleResultStatus.PENDING,
        operation_id=operation_id,
        pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
        decision=decision,
        continuation=continuation,
        error=failure,
    )
    failed_with_inner = workspace_lifecycle_result(
        parts,
        status=WorkspaceLifecycleResultStatus.PENDING,
        operation_id=operation_id,
        pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
        decision=decision,
        continuation=continuation,
        project_session_result=inner,
        error=failure,
    )

    assert ordinary.error is None
    assert failed_without_inner.project_session_result is None
    assert failed_with_inner.project_session_result is inner


@pytest.mark.parametrize(
    "case",
    (
        "workspace_mismatch",
        "continuation_workspace_mismatch",
        "inner_without_error",
        "non_rejected_inner",
        "different_inner_error",
    ),
)
def test_workspace_lifecycle_result_rejects_invalid_exit_decision_matrix(
    tmp_path: Path, workspace_lifecycle_result_parts, case: str
) -> None:
    parts = workspace_lifecycle_result_parts
    state = parts["state"]
    operation_id = "exit-operation-id"
    decision = exit_aggregate_decision(
        tmp_path,
        workspace_id=state.workspace_id,
        operation_id=operation_id,
    )
    continuation = lifecycle_continuation(
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
        operation_id=operation_id,
        decision_id=decision.decision_id,
        workspace_id=state.workspace_id,
    )
    failure = ProjectSessionError(
        ProjectSessionErrorCode.OPERATION_STALE,
        "Save operation failed",
        "saving",
        "inner-save-operation",
    )
    other_failure = ProjectSessionError(
        ProjectSessionErrorCode.PROJECT_STALE,
        "Different failure",
        "saving",
        "inner-save-operation",
    )
    rejected_inner = ProjectSessionOperationResult(
        ProjectSessionOperationStatus.REJECTED,
        "inner-save-operation",
        parts["inner_committed"].session_id,
        parts["inner_committed"].observation,
        failure,
    )
    values = {
        "status": WorkspaceLifecycleResultStatus.PENDING,
        "operation_id": operation_id,
        "pending_kind": WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
        "decision": decision,
        "continuation": continuation,
    }
    if case == "workspace_mismatch":
        values["decision"] = exit_aggregate_decision(
            tmp_path,
            workspace_id="other-workspace-id",
            operation_id=operation_id,
        )
    elif case == "continuation_workspace_mismatch":
        values["continuation"] = lifecycle_continuation(
            WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
            operation_id=operation_id,
            decision_id=decision.decision_id,
            workspace_id="other-workspace-id",
        )
    elif case == "inner_without_error":
        values["project_session_result"] = rejected_inner
    elif case == "non_rejected_inner":
        values["project_session_result"] = parts["inner_committed"]
        values["error"] = failure
    else:
        values["project_session_result"] = rejected_inner
        values["error"] = other_failure

    with pytest.raises(ValueError):
        workspace_lifecycle_result(parts, **values)


def test_workspace_lifecycle_result_accepts_exit_child_terminal_continuation(
    workspace_lifecycle_result_parts,
) -> None:
    parts = workspace_lifecycle_result_parts
    operation_id = "exit-operation-id"
    continuation = lifecycle_continuation(
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
        operation_id=operation_id,
        workspace_id=parts["state"].workspace_id,
    )

    result = workspace_lifecycle_result(
        parts,
        status=WorkspaceLifecycleResultStatus.PENDING,
        operation_id=operation_id,
        pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
        continuation=continuation,
    )

    assert result.continuation is continuation


@pytest.mark.parametrize("mismatch", ("operation", "workspace"))
def test_workspace_lifecycle_result_rejects_stale_exit_child_continuation(
    workspace_lifecycle_result_parts, mismatch: str
) -> None:
    parts = workspace_lifecycle_result_parts
    operation_id = "exit-operation-id"
    continuation = lifecycle_continuation(
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
        operation_id=("other-operation" if mismatch == "operation" else operation_id),
        workspace_id=(
            "other-workspace-id"
            if mismatch == "workspace"
            else parts["state"].workspace_id
        ),
    )

    with pytest.raises(ValueError):
        workspace_lifecycle_result(
            parts,
            status=WorkspaceLifecycleResultStatus.PENDING,
            operation_id=operation_id,
            pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
            continuation=continuation,
        )


@pytest.mark.parametrize(
    "kind",
    (
        WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION,
        WorkspaceLifecycleContinuationKind.CLOSE_DIRTY,
        WorkspaceLifecycleContinuationKind.CLOSE_TASK,
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
    ),
)
def test_workspace_lifecycle_continuation_accepts_closed_kind_correlation(
    kind: WorkspaceLifecycleContinuationKind,
) -> None:
    continuation = lifecycle_continuation(kind)

    assert continuation.kind is kind
    correlation = (
        continuation.tab_id,
        continuation.session_id,
        continuation.expected_tab_revision,
        continuation.expected_session_revision,
        continuation.runtime_id,
        continuation.expected_runtime_revision,
        continuation.expected_runtime_generation,
    )
    if kind in (
        WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION,
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
    ):
        assert correlation == (None,) * 7
    else:
        assert all(value is not None for value in correlation)
    assert (continuation.workspace_id is not None) is (
        kind is WorkspaceLifecycleContinuationKind.EXIT_APPLICATION
    )


@pytest.mark.parametrize(
    ("field_name", "value", "expected_exception"),
    (
        ("continuation_id", 7, TypeError),
        ("operation_id", None, TypeError),
        ("decision_id", "   ", ValueError),
    ),
)
def test_workspace_lifecycle_continuation_rejects_invalid_base_identity(
    field_name: str,
    value: object,
    expected_exception: type[Exception],
) -> None:
    with pytest.raises(expected_exception):
        lifecycle_continuation(
            WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION,
            **{field_name: value},
        )


def test_workspace_lifecycle_continuation_rejects_invalid_kind() -> None:
    with pytest.raises(TypeError):
        lifecycle_continuation("legacy_migration")


@pytest.mark.parametrize("workspace_id", (None, "", "   ", 7))
def test_exit_continuation_requires_valid_workspace_identity(
    workspace_id: object,
) -> None:
    with pytest.raises((TypeError, ValueError)):
        lifecycle_continuation(
            WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
            workspace_id=workspace_id,
        )


@pytest.mark.parametrize(
    "field_name",
    (
        "tab_id",
        "session_id",
        "expected_tab_revision",
        "expected_session_revision",
        "runtime_id",
        "expected_runtime_revision",
        "expected_runtime_generation",
    ),
)
def test_exit_continuation_rejects_tab_or_runtime_correlation(
    field_name: str,
) -> None:
    values = {
        "tab_id": "tab-id",
        "session_id": "session-id",
        "expected_tab_revision": 0,
        "expected_session_revision": 0,
        "runtime_id": "runtime-id",
        "expected_runtime_revision": 0,
        "expected_runtime_generation": 0,
    }
    with pytest.raises(ValueError):
        lifecycle_continuation(
            WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
            **{field_name: values[field_name]},
        )


@pytest.mark.parametrize(
    "kind",
    (
        WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION,
        WorkspaceLifecycleContinuationKind.CLOSE_DIRTY,
        WorkspaceLifecycleContinuationKind.CLOSE_TASK,
    ),
)
def test_non_exit_continuation_rejects_workspace_identity(
    kind: WorkspaceLifecycleContinuationKind,
) -> None:
    with pytest.raises(ValueError):
        lifecycle_continuation(kind, workspace_id="workspace-id")


@pytest.mark.parametrize(
    ("field_name", "value"),
    (
        ("tab_id", "tab-id"),
        ("session_id", "session-id"),
        ("expected_tab_revision", 0),
        ("expected_session_revision", 0),
        ("runtime_id", "runtime-id"),
        ("expected_runtime_revision", 0),
        ("expected_runtime_generation", 0),
    ),
)
def test_legacy_continuation_rejects_tab_or_runtime_correlation(
    field_name: str, value: object
) -> None:
    with pytest.raises(ValueError):
        lifecycle_continuation(
            WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION,
            **{field_name: value},
        )


@pytest.mark.parametrize(
    "kind",
    (
        WorkspaceLifecycleContinuationKind.CLOSE_DIRTY,
        WorkspaceLifecycleContinuationKind.CLOSE_TASK,
    ),
)
@pytest.mark.parametrize(
    "field_name",
    (
        "tab_id",
        "session_id",
        "expected_tab_revision",
        "expected_session_revision",
        "runtime_id",
        "expected_runtime_revision",
        "expected_runtime_generation",
    ),
)
def test_close_continuation_requires_complete_correlation(
    kind: WorkspaceLifecycleContinuationKind, field_name: str
) -> None:
    with pytest.raises(ValueError):
        lifecycle_continuation(kind, **{field_name: None})


@pytest.mark.parametrize(
    "field_name",
    ("tab_id", "session_id", "runtime_id"),
)
@pytest.mark.parametrize(
    ("value", "expected_exception"),
    (("   ", ValueError), (7, TypeError)),
)
def test_close_continuation_rejects_invalid_correlation_identity(
    field_name: str,
    value: object,
    expected_exception: type[Exception],
) -> None:
    with pytest.raises(expected_exception):
        lifecycle_continuation(
            WorkspaceLifecycleContinuationKind.CLOSE_DIRTY,
            **{field_name: value},
        )


@pytest.mark.parametrize(
    "field_name",
    (
        "expected_tab_revision",
        "expected_session_revision",
        "expected_runtime_revision",
        "expected_runtime_generation",
    ),
)
@pytest.mark.parametrize("value", (True, -1, "1"))
def test_close_continuation_rejects_invalid_revision(
    field_name: str, value: object
) -> None:
    with pytest.raises(ValueError):
        lifecycle_continuation(
            WorkspaceLifecycleContinuationKind.CLOSE_TASK,
            **{field_name: value},
        )


@pytest.mark.parametrize(
    "case",
    ("cancel", "legacy", "close_dirty", "close_task", "exit"),
)
def test_continue_workspace_lifecycle_request_accepts_closed_payload_matrix(
    case: str,
) -> None:
    cases = {
        "cancel": {
            "continuation": lifecycle_continuation(
                WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION
            ),
            "cancel": True,
        },
        "legacy": {
            "continuation": lifecycle_continuation(
                WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION
            ),
            "migration_intent": migration_intent(),
        },
        "close_dirty": {
            "continuation": lifecycle_continuation(
                WorkspaceLifecycleContinuationKind.CLOSE_DIRTY
            ),
            "dirty_decision": ExitTabDecision.SAVE,
        },
        "close_task": {
            "continuation": lifecycle_continuation(
                WorkspaceLifecycleContinuationKind.CLOSE_TASK
            ),
            "task_action": CloseTaskAction.WAIT,
        },
        "exit": {
            "continuation": lifecycle_continuation(
                WorkspaceLifecycleContinuationKind.EXIT_APPLICATION
            ),
            "exit_plan": exit_workspace_plan(),
        },
    }

    request = ContinueWorkspaceLifecycleRequest(**cases[case])

    assert isinstance(request, ContinueWorkspaceLifecycleRequest)


@pytest.mark.parametrize(
    ("case", "expected_exception"),
    (
        ("invalid_continuation", TypeError),
        ("invalid_cancel", TypeError),
        ("cancel_with_payload", ValueError),
        ("resume_without_payload", ValueError),
        ("legacy_with_dirty", ValueError),
        ("close_dirty_with_migration", ValueError),
        ("close_task_with_dirty", ValueError),
        ("multiple_payloads", ValueError),
        ("invalid_migration_type", TypeError),
        ("invalid_dirty_type", TypeError),
        ("invalid_task_type", TypeError),
        ("invalid_exit_plan_type", TypeError),
        ("exit_with_dirty", ValueError),
        ("legacy_with_exit_plan", ValueError),
    ),
)
def test_continue_workspace_lifecycle_request_rejects_illegal_payload_matrix(
    case: str, expected_exception: type[Exception]
) -> None:
    legacy = lifecycle_continuation(
        WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION
    )
    close_dirty = lifecycle_continuation(
        WorkspaceLifecycleContinuationKind.CLOSE_DIRTY
    )
    close_task = lifecycle_continuation(
        WorkspaceLifecycleContinuationKind.CLOSE_TASK
    )
    exit_application = lifecycle_continuation(
        WorkspaceLifecycleContinuationKind.EXIT_APPLICATION
    )
    intent = migration_intent()
    cases = {
        "invalid_continuation": {"continuation": object(), "cancel": True},
        "invalid_cancel": {"continuation": legacy, "cancel": 1},
        "cancel_with_payload": {
            "continuation": legacy,
            "migration_intent": intent,
            "cancel": True,
        },
        "resume_without_payload": {"continuation": legacy},
        "legacy_with_dirty": {
            "continuation": legacy,
            "dirty_decision": ExitTabDecision.DISCARD,
        },
        "close_dirty_with_migration": {
            "continuation": close_dirty,
            "migration_intent": intent,
        },
        "close_task_with_dirty": {
            "continuation": close_task,
            "dirty_decision": ExitTabDecision.SAVE,
        },
        "multiple_payloads": {
            "continuation": legacy,
            "migration_intent": intent,
            "dirty_decision": ExitTabDecision.SAVE,
        },
        "invalid_migration_type": {
            "continuation": legacy,
            "migration_intent": object(),
        },
        "invalid_dirty_type": {
            "continuation": close_dirty,
            "dirty_decision": "save",
        },
        "invalid_task_type": {
            "continuation": close_task,
            "task_action": "wait",
        },
        "invalid_exit_plan_type": {
            "continuation": exit_application,
            "exit_plan": object(),
        },
        "exit_with_dirty": {
            "continuation": exit_application,
            "dirty_decision": ExitTabDecision.SAVE,
        },
        "legacy_with_exit_plan": {
            "continuation": legacy,
            "exit_plan": exit_workspace_plan(),
        },
    }

    with pytest.raises(expected_exception):
        ContinueWorkspaceLifecycleRequest(**cases[case])


@pytest.mark.parametrize("source_schema", PROJECT_JSON_LEGACY_SCHEMAS)
@pytest.mark.parametrize(
    "required_mode",
    (
        ProjectMigrationMode.CREATE_EMPTY_GRAPH,
        ProjectMigrationMode.USE_EXISTING_GRAPH,
    ),
)
def test_legacy_migration_decision_accepts_closed_timeline_matrix(
    tmp_path: Path,
    source_schema: str,
    required_mode: ProjectMigrationMode,
) -> None:
    source_timeline = None
    timeline_id = "target-timeline-id"
    if required_mode is ProjectMigrationMode.USE_EXISTING_GRAPH:
        source_timeline = legacy_timeline_observation()
        timeline_id = source_timeline.timeline_id

    decision = legacy_migration_decision(
        tmp_path,
        source_schema=source_schema,
        required_mode=required_mode,
        timeline_id=timeline_id,
        source_timeline=source_timeline,
    )

    assert decision.source_schema == source_schema
    assert decision.required_mode is required_mode
    assert decision.source_timeline is source_timeline


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    ((7, TypeError), ("", ValueError), ("   ", ValueError)),
)
def test_legacy_timeline_observation_rejects_invalid_identity(
    value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        legacy_timeline_observation(timeline_id=value)


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    (
        (7, TypeError),
        ("", ValueError),
        ("   ", ValueError),
        (" Legacy Timeline", ValueError),
        ("Legacy Timeline ", ValueError),
    ),
)
def test_legacy_timeline_observation_rejects_invalid_name(
    value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        legacy_timeline_observation(name=value)


@pytest.mark.parametrize("value", ("25/1", object()))
def test_legacy_timeline_observation_rejects_invalid_edit_rate(value: object) -> None:
    with pytest.raises(TypeError):
        legacy_timeline_observation(edit_rate=value)


@pytest.mark.parametrize(
    "field_name",
    ("decision_id", "operation_id", "sequence_id", "timeline_id"),
)
@pytest.mark.parametrize(
    ("value", "expected_exception"),
    ((7, TypeError), ("", ValueError), ("   ", ValueError)),
)
def test_legacy_migration_decision_rejects_invalid_identity(
    tmp_path: Path,
    field_name: str,
    value: object,
    expected_exception: type[Exception],
) -> None:
    with pytest.raises(expected_exception):
        legacy_migration_decision(tmp_path, **{field_name: value})


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    (("C:/legacy.movix", TypeError), (Path("legacy.movix"), ValueError)),
)
def test_legacy_migration_decision_requires_absolute_path(
    tmp_path: Path, value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        legacy_migration_decision(tmp_path, path=value)


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    ((7, TypeError), ("movix.project.v0.3", ValueError), ("unknown", ValueError)),
)
def test_legacy_migration_decision_rejects_invalid_source_schema(
    tmp_path: Path, value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        legacy_migration_decision(tmp_path, source_schema=value)


def test_legacy_migration_decision_rejects_invalid_mode(tmp_path: Path) -> None:
    with pytest.raises(TypeError):
        legacy_migration_decision(tmp_path, required_mode="create_empty_graph")


def test_legacy_migration_decision_rejects_invalid_source_type(
    tmp_path: Path,
) -> None:
    with pytest.raises(TypeError):
        legacy_migration_decision(tmp_path, source_timeline=object())


def test_create_empty_graph_rejects_source_timeline(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        legacy_migration_decision(
            tmp_path,
            source_timeline=legacy_timeline_observation(),
        )


def test_use_existing_graph_requires_source_timeline(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        legacy_migration_decision(
            tmp_path,
            required_mode=ProjectMigrationMode.USE_EXISTING_GRAPH,
        )


def test_use_existing_graph_requires_exact_source_timeline_id(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError):
        legacy_migration_decision(
            tmp_path,
            required_mode=ProjectMigrationMode.USE_EXISTING_GRAPH,
            timeline_id="other-timeline-id",
            source_timeline=legacy_timeline_observation(),
        )


@pytest.mark.parametrize(
    "allowed",
    (
        (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
        (ExitTabDecision.DISCARD,),
    ),
)
def test_close_dirty_decision_accepts_complete_or_subset_allowed(
    tmp_path: Path, allowed: tuple[ExitTabDecision, ...]
) -> None:
    decision = close_dirty_decision(tmp_path, allowed=allowed)

    assert decision.allowed == allowed
    assert decision.path.is_absolute()
    assert len(decision.semantic_sha256) == 64


def test_workspace_close_dirty_owner_constructs_valid_decision(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "close-dirty.movix").resolve())
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    state = workspace.observe()
    tab = state.tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()

    result = request_close_tab(workspace, tab.tab_id)

    assert result.status is WorkspaceLifecycleResultStatus.PENDING
    assert result.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    assert isinstance(result.decision, CloseDirtyDecision)
    assert result.continuation is not None
    assert result.decision.tab_id == tab.tab_id
    assert result.decision.session_id == tab.session_id
    assert result.decision.runtime_id == tab.runtime_id
    assert result.workspace_state.workspace_revision == state.workspace_revision + 1
    prepared_tab = result.workspace_state.tabs[0]
    prepared_observation = session.observe()
    assert prepared_tab.status is ProjectTabStatus.CLOSE_PREPARING
    assert prepared_tab.tab_revision == tab.tab_revision + 1
    assert prepared_tab.session_revision == tab.session_revision + 1
    assert prepared_tab.operation_id == result.operation_id
    assert prepared_observation.state.status is ProjectSessionStatus.CLOSE_PREPARING
    assert prepared_observation.state.operation_id == result.operation_id
    assert prepared_observation.state.is_dirty
    assert result.decision.expected_tab_revision == prepared_tab.tab_revision
    assert result.decision.expected_session_revision == prepared_tab.session_revision
    assert result.decision.expected_runtime_revision == tab.runtime_revision
    assert result.decision.expected_runtime_generation == tab.runtime_generation
    assert result.decision.semantic_sha256 == prepared_observation.semantic_snapshot.sha256
    assert result.decision.path == prepared_observation.state.path
    assert result.continuation.expected_tab_revision == prepared_tab.tab_revision
    assert result.continuation.expected_session_revision == prepared_tab.session_revision
    assert result.continuation.expected_runtime_revision == tab.runtime_revision
    assert result.continuation.expected_runtime_generation == tab.runtime_generation
    assert prepared_observation.project.to_dict() == before.project.to_dict()
    assert prepared_observation.editing.history == before.editing.history

    version = session.editing.observe().version
    blocked = (
        session.editing.execute(
            ProjectEditRequest(
                expected=version,
                operations=(ReplaceProgramSettingsEdit(settings(width=640)),),
                name="Blocked close edit",
            )
        ),
        session.editing.undo(expected=version),
        session.editing.redo(expected=version),
    )
    for edit_result in blocked:
        assert edit_result.status is ProjectEditStatus.REJECTED
        assert edit_result.error is not None
        assert edit_result.error.code is ProjectEditingErrorCode.SESSION_NOT_EDITABLE


def test_dirty_close_cancel_restores_exact_ready_session(tmp_path: Path) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "cancel-close.movix").resolve())
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    assert isinstance(pending.decision, CloseDirtyDecision)
    request = ContinueWorkspaceLifecycleRequest(
        pending.continuation,
        cancel=True,
    )

    cancelled = workspace.continue_lifecycle(request)

    assert cancelled.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert cancelled.operation_id == pending.operation_id
    assert cancelled.project_session_result is not None
    assert (
        cancelled.project_session_result.status
        is ProjectSessionOperationStatus.CANCELLED
    )
    assert cancelled.project_session_result.operation_id == pending.operation_id
    after = session.observe()
    after_tab = cancelled.workspace_state.tabs[0]
    assert after.state.status is ProjectSessionStatus.READY
    assert after.state.operation_id is None
    assert after.state.is_dirty
    assert after.state.session_revision == pending.decision.expected_session_revision + 1
    assert after_tab.tab_revision == pending.decision.expected_tab_revision + 1
    assert (
        cancelled.workspace_state.workspace_revision
        == pending.workspace_state.workspace_revision + 1
    )
    assert cancelled.workspace_state.current_tab_id == after_tab.tab_id
    assert after.project.to_dict() == before.project.to_dict()
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing.history == before.editing.history
    assert after.state.path == before.state.path
    assert pending.continuation.continuation_id not in workspace._pending_close

    before_replay = workspace.observe()
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "unknown"}
    assert replay.workspace_state == before_replay


def test_dirty_close_cancel_keeps_new_current_tab_unchanged(tmp_path: Path) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "a.movix").resolve(), "A")
    new_project(workspace, (tmp_path / "b.movix").resolve(), "B")
    state = workspace.observe()
    a_tab, b_tab = state.tabs
    switched_to_a = workspace.switch_current_tab(
        SwitchCurrentTabRequest(a_tab.tab_id, state.workspace_revision)
    )
    assert switched_to_a.status is WorkspaceLifecycleResultStatus.COMMITTED
    a_tab = switched_to_a.workspace_state.tabs[0]
    edit_settings(workspace, a_tab, width=1_280)
    a_tab = workspace.observe().tabs[0]
    a_session = workspace.get_project_session(
        tab_id=a_tab.tab_id,
        session_id=a_tab.session_id,
    )
    a_before = a_session.observe()
    pending = request_close_tab(workspace, a_tab.tab_id)
    assert pending.continuation is not None

    switched_to_b = workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            b_tab.tab_id,
            pending.workspace_state.workspace_revision,
        )
    )
    assert switched_to_b.status is WorkspaceLifecycleResultStatus.COMMITTED
    b_before = next(
        tab for tab in switched_to_b.workspace_state.tabs if tab.tab_id == b_tab.tab_id
    )
    b_session = workspace.get_project_session(
        tab_id=b_before.tab_id,
        session_id=b_before.session_id,
    )
    b_session_before = b_session.observe()

    cancelled = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(pending.continuation, cancel=True)
    )

    assert cancelled.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert cancelled.workspace_state.current_tab_id == b_tab.tab_id
    a_after_tab = next(
        tab for tab in cancelled.workspace_state.tabs if tab.tab_id == a_tab.tab_id
    )
    b_after = next(
        tab for tab in cancelled.workspace_state.tabs if tab.tab_id == b_tab.tab_id
    )
    a_after = a_session.observe()
    assert a_after_tab.status is ProjectTabStatus.READY
    assert a_after.state.status is ProjectSessionStatus.READY
    assert a_after.state.is_dirty
    assert a_after.project.to_dict() == a_before.project.to_dict()
    assert a_after.editing.history == a_before.editing.history
    assert b_after == b_before
    b_session_after = b_session.observe()
    assert b_session_after.state == b_session_before.state
    assert b_session_after.semantic_snapshot == b_session_before.semantic_snapshot
    assert b_session_after.editing == b_session_before.editing
    assert b_session_after.project.to_dict() == b_session_before.project.to_dict()
    assert (
        cancelled.workspace_state.workspace_revision
        == switched_to_b.workspace_state.workspace_revision + 1
    )


def test_dirty_close_cancel_is_single_flight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "concurrent-close.movix").resolve())
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    request = ContinueWorkspaceLifecycleRequest(pending.continuation, cancel=True)
    cancel_entered = Event()
    release_cancel = Event()
    cancel_calls = 0
    real_cancel_pending = workspace._cancel_pending_close
    session_type = type(session)
    real_cancel_close = session_type._cancel_close_state

    def blocking_cancel_pending(*args, **kwargs):
        cancel_entered.set()
        if not release_cancel.wait(timeout=5):
            raise AssertionError("close cancel test gate was not released")
        return real_cancel_pending(*args, **kwargs)

    def count_cancel_close(exact_session, *args, **kwargs):
        nonlocal cancel_calls
        if exact_session is session:
            cancel_calls += 1
        return real_cancel_close(exact_session, *args, **kwargs)

    monkeypatch.setattr(workspace, "_cancel_pending_close", blocking_cancel_pending)
    monkeypatch.setattr(session_type, "_cancel_close_state", count_cancel_close)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first_future = executor.submit(workspace.continue_lifecycle, request)
        try:
            assert cancel_entered.wait(timeout=5)
            in_flight_state = workspace.observe()
            second = workspace.continue_lifecycle(request)
            assert second.status is WorkspaceLifecycleResultStatus.REJECTED
            assert isinstance(second.error, WorkspaceOperationError)
            assert second.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
            assert dict(second.error.details) == {"reason": "in_flight"}
            assert second.workspace_state == in_flight_state
            assert cancel_calls == 0
        finally:
            release_cancel.set()
        first = first_future.result(timeout=5)

    assert first.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert cancel_calls == 1
    assert (
        first.workspace_state.workspace_revision
        == pending.workspace_state.workspace_revision + 1
    )
    assert first.workspace_state.tabs[0].status is ProjectTabStatus.READY
    assert pending.continuation.continuation_id not in workspace._pending_close

    before_replay = workspace.observe()
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "unknown"}
    assert replay.workspace_state == before_replay
    assert cancel_calls == 1


def test_dirty_close_discard_commits_terminal_without_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = Workspace()
    target = (tmp_path / "discard-close.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    internal_tab = workspace._tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    editing = session.editing
    terminal_editing = editing.observe()
    source_bytes_before = target.read_bytes()
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    assert isinstance(pending.decision, CloseDirtyDecision)
    request = ContinueWorkspaceLifecycleRequest(
        pending.continuation,
        dirty_decision=ExitTabDecision.DISCARD,
    )
    acceptance_states = []
    acceptance_results = []
    accepted_tab_revisions = []
    begin_calls = 0
    commit_calls = 0
    session_type = type(session)
    real_prepare_close = session_type._prepare_close_state
    real_begin_close = session_type._begin_close_state
    real_commit_close = session_type._commit_close_state
    real_commit_accepted = workspace._commit_accepted_close

    def unexpected_prepare(exact_session, *args, **kwargs):
        if exact_session is session:
            raise AssertionError("Discard must not prepare the exact session again")
        return real_prepare_close(exact_session, *args, **kwargs)

    def count_begin(exact_session, *args, **kwargs):
        nonlocal begin_calls
        if exact_session is session:
            begin_calls += 1
        return real_begin_close(exact_session, *args, **kwargs)

    def count_commit(exact_session, *args, **kwargs):
        nonlocal commit_calls
        if exact_session is session:
            commit_calls += 1
        return real_commit_close(exact_session, *args, **kwargs)

    def capture_acceptance(*args, **kwargs):
        acceptance_states.append(workspace.observe())
        acceptance_results.append(
            session._resolve_close_completion(kwargs["accepted"])
        )
        accepted_tab_revisions.append(kwargs["accepted_tab_revision"])
        return real_commit_accepted(*args, **kwargs)

    def unexpected_io(*args, **kwargs):
        raise AssertionError("Discard must not execute Save or publication I/O")

    monkeypatch.setattr(session_type, "_prepare_close_state", unexpected_prepare)
    monkeypatch.setattr(session_type, "_begin_close_state", count_begin)
    monkeypatch.setattr(session_type, "_commit_close_state", count_commit)
    monkeypatch.setattr(workspace, "_commit_accepted_close", capture_acceptance)
    monkeypatch.setattr(workspace, "save_project", unexpected_io)
    monkeypatch.setattr(workspace, "_publish", unexpected_io)

    committed = workspace.continue_lifecycle(request)

    assert len(acceptance_states) == 1
    assert len(acceptance_results) == 1
    accepted = acceptance_states[0]
    accepted_result = acceptance_results[0]
    assert accepted.workspace_revision == pending.workspace_state.workspace_revision + 1
    assert len(accepted.tabs) == 1
    assert accepted.tabs[0].status is ProjectTabStatus.CLOSING
    assert accepted.tabs[0].tab_revision == pending.decision.expected_tab_revision + 1
    assert (
        accepted.tabs[0].session_revision
        == pending.decision.expected_session_revision + 1
    )
    assert accepted_tab_revisions == [accepted.tabs[0].tab_revision]
    assert (
        accepted_result.status
        is ProjectSessionOperationStatus.COMMITTED
    )
    assert accepted_result.operation_id == pending.operation_id
    assert accepted_result.session_id == pending.decision.session_id
    assert (
        accepted_result.observation.state.status
        is ProjectSessionStatus.CLOSING
    )
    assert (
        accepted_result.observation.state.session_revision
        == accepted.tabs[0].session_revision
    )
    assert accepted_result.observation.state.path == pending.decision.path
    assert not accepted.operations
    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.operation_id == pending.operation_id
    assert committed.project_session_result is not None
    assert (
        committed.project_session_result.status
        is ProjectSessionOperationStatus.COMMITTED
    )
    assert (
        committed.project_session_result.observation.state.status
        is ProjectSessionStatus.CLOSED
    )
    assert committed.project_session_result.observation.project is None
    assert committed.project_session_result.observation.semantic_snapshot is None
    assert committed.workspace_state.workspace_revision == accepted.workspace_revision + 1
    assert not committed.workspace_state.tabs
    assert committed.workspace_state.current_tab_id is None
    assert not committed.workspace_state.operations
    assert internal_tab.tab_revision == pending.decision.expected_tab_revision + 2
    assert pending.continuation.continuation_id not in workspace._pending_close
    assert begin_calls == 1
    assert commit_calls == 1
    assert target.read_bytes() == source_bytes_before

    terminal = session.observe()
    assert terminal.state.status is ProjectSessionStatus.CLOSED
    assert terminal.state.session_revision == pending.decision.expected_session_revision + 2
    assert terminal.project is None
    assert terminal.semantic_snapshot is None
    assert editing.observe() == terminal_editing
    version = terminal_editing.version
    rejected_mutations = (
        editing.execute(
            ProjectEditRequest(
                expected=version,
                operations=(ReplaceProgramSettingsEdit(settings(width=640)),),
                name="Stale discarded edit",
            )
        ),
        editing.undo(expected=version),
        editing.redo(expected=version),
    )
    for result in rejected_mutations:
        assert result.status is ProjectEditStatus.REJECTED
        assert result.error is not None
        assert result.error.code is ProjectEditingErrorCode.SESSION_STALE

    before_replay = workspace.observe()
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "unknown"}
    assert replay.workspace_state == before_replay
    assert begin_calls == 1
    assert commit_calls == 1


def test_dirty_close_discard_keeps_new_current_tab_unchanged(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    a_target = (tmp_path / "discard-a.movix").resolve()
    new_project(workspace, a_target, "A")
    new_project(workspace, (tmp_path / "discard-b.movix").resolve(), "B")
    state = workspace.observe()
    a_tab, b_tab = state.tabs
    switched_to_a = workspace.switch_current_tab(
        SwitchCurrentTabRequest(a_tab.tab_id, state.workspace_revision)
    )
    assert switched_to_a.status is WorkspaceLifecycleResultStatus.COMMITTED
    a_tab = switched_to_a.workspace_state.tabs[0]
    edit_settings(workspace, a_tab, width=1_280)
    a_tab = workspace.observe().tabs[0]
    a_session = workspace.get_project_session(
        tab_id=a_tab.tab_id,
        session_id=a_tab.session_id,
    )
    source_bytes_before = a_target.read_bytes()
    pending = request_close_tab(workspace, a_tab.tab_id)
    assert pending.continuation is not None

    switched_to_b = workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            b_tab.tab_id,
            pending.workspace_state.workspace_revision,
        )
    )
    assert switched_to_b.status is WorkspaceLifecycleResultStatus.COMMITTED
    b_before = next(
        tab for tab in switched_to_b.workspace_state.tabs if tab.tab_id == b_tab.tab_id
    )
    b_session = workspace.get_project_session(
        tab_id=b_before.tab_id,
        session_id=b_before.session_id,
    )
    b_session_before = b_session.observe()

    committed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            dirty_decision=ExitTabDecision.DISCARD,
        )
    )

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.workspace_state.current_tab_id == b_tab.tab_id
    assert len(committed.workspace_state.tabs) == 1
    b_after = committed.workspace_state.tabs[0]
    assert b_after == b_before
    assert (
        committed.workspace_state.workspace_revision
        == switched_to_b.workspace_state.workspace_revision + 2
    )
    assert a_session.observe().state.status is ProjectSessionStatus.CLOSED
    b_session_after = b_session.observe()
    assert b_session_after.state == b_session_before.state
    assert b_session_after.semantic_snapshot == b_session_before.semantic_snapshot
    assert b_session_after.editing == b_session_before.editing
    assert b_session_after.project.to_dict() == b_session_before.project.to_dict()
    assert a_target.read_bytes() == source_bytes_before


def test_accepted_close_helper_uses_close_save_revision_evidence(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "accepted-close-save.movix").resolve())
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    pending_result = request_close_tab(workspace, tab.tab_id)
    assert pending_result.continuation is not None
    assert isinstance(pending_result.decision, CloseDirtyDecision)
    pending = workspace._pending_close[
        pending_result.continuation.continuation_id
    ]
    internal_tab = workspace._tabs[0]

    prepared_save = session._prepare_close_save(pending.prepared)
    accepted = session._complete_close_save_state(prepared_save, succeeded=True)
    assert accepted.status is ProjectSessionOperationStatus.COMMITTED
    assert accepted.state.status is ProjectSessionStatus.CLOSING
    assert (
        accepted.state.session_revision
        == pending.decision.expected_session_revision + 2
    )
    with workspace._lock:
        pending.claim_state = workspace_module._PendingCloseClaimState.IN_FLIGHT
        del workspace._pending_close[pending.continuation.continuation_id]
        internal_tab.tab_revision += 2
        accepted_tab_revision = internal_tab.tab_revision
        workspace._revision += 2
    accepted_workspace = workspace.observe()

    committed = workspace._commit_accepted_close(
        tab=internal_tab,
        pending=pending,
        accepted=accepted,
        accepted_tab_revision=accepted_tab_revision,
    )

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.project_session_result is not None
    assert (
        committed.project_session_result.observation.state.status
        is ProjectSessionStatus.CLOSED
    )
    assert (
        committed.workspace_state.workspace_revision
        == accepted_workspace.workspace_revision + 1
    )
    assert not committed.workspace_state.tabs
    assert internal_tab.tab_revision == accepted_tab_revision + 1


def test_accepted_close_helper_rejects_bad_evidence_before_terminal_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "bad-close-evidence.movix").resolve())
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    pending_result = request_close_tab(workspace, tab.tab_id)
    assert pending_result.continuation is not None
    pending = workspace._pending_close[
        pending_result.continuation.continuation_id
    ]
    internal_tab = workspace._tabs[0]
    accepted = session._begin_close_state(pending.prepared)
    assert accepted.status is ProjectSessionOperationStatus.COMMITTED
    with workspace._lock:
        pending.claim_state = workspace_module._PendingCloseClaimState.IN_FLIGHT
        del workspace._pending_close[pending.continuation.continuation_id]
        internal_tab.tab_revision += 1
        workspace._revision += 1
    before = workspace.observe()
    session_type = type(session)
    real_commit_close = session_type._commit_close_state

    def unexpected_terminal(exact_session, *args, **kwargs):
        if exact_session is session:
            raise AssertionError("invalid acceptance evidence reached terminal commit")
        return real_commit_close(exact_session, *args, **kwargs)

    monkeypatch.setattr(session_type, "_commit_close_state", unexpected_terminal)
    with pytest.raises(WorkspaceInvariantError, match="owner is inconsistent"):
        workspace._commit_accepted_close(
            tab=internal_tab,
            pending=pending,
            accepted=accepted,
            accepted_tab_revision=internal_tab.tab_revision + 1,
        )

    assert workspace.observe() == before
    assert session.observe().state.status is ProjectSessionStatus.CLOSING
    assert workspace._tabs == [internal_tab]


def test_dirty_close_save_publishes_and_commits_terminal(tmp_path: Path) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    target = (tmp_path / "close-save.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    source_bytes_before = storage.read_file(target)
    committed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            dirty_decision=ExitTabDecision.SAVE,
        )
    )

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.project_session_result is not None
    assert committed.project_session_result.observation.state.status is ProjectSessionStatus.CLOSED
    assert committed.workspace_state.tabs == ()
    assert storage.read_file(target) != source_bytes_before
    assert not storage.remaining_temporaries
    assert pending.continuation.continuation_id not in workspace._pending_close


def test_dirty_close_save_not_published_returns_ready_dirty_and_retryable(
    tmp_path: Path,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    target = (tmp_path / "close-save-failure.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    source_bytes_before = storage.read_file(target)
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)

    rejected = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            dirty_decision=ExitTabDecision.SAVE,
        )
    )

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert rejected.project_session_result is not None
    assert rejected.project_session_result.observation.state.status is ProjectSessionStatus.READY
    assert rejected.project_session_result.observation.state.is_dirty
    assert storage.read_file(target) == source_bytes_before
    assert not storage.remaining_temporaries
    retry = request_close_tab(workspace, tab.tab_id)
    assert retry.status is WorkspaceLifecycleResultStatus.PENDING


def test_dirty_close_save_unknown_is_quarantined_without_retry_or_discard(
    tmp_path: Path,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    target = (tmp_path / "close-save-unknown.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    storage.queue_outcome(
        _ProjectPublicationDisposition.OUTCOME_UNKNOWN,
        publish_on_unknown=True,
    )

    with pytest.raises(WorkspaceInvariantError):
        workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                pending.continuation,
                dirty_decision=ExitTabDecision.SAVE,
            )
        )

    assert len(workspace._quarantined) == 1
    assert workspace.observe().tabs[0].status is ProjectTabStatus.SAVING
    before = workspace.observe()
    replay = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            dirty_decision=ExitTabDecision.SAVE,
        )
    )
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "in_flight"}
    assert workspace.observe() == before


def test_dirty_close_save_plan_mismatch_rejects_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    target = (tmp_path / "close-save-plan-mismatch.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    source_bytes_before = storage.read_file(target)
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    real_prepare = storage.prepare_publication
    publish_calls = 0

    def mismatched_prepare(request):
        plan = real_prepare(request)
        mismatched = replace(plan, snapshot_sha256="0" * 64)
        storage._records[plan.plan_id].plan = mismatched
        return mismatched

    def unexpected_publish(*args, **kwargs):
        nonlocal publish_calls
        publish_calls += 1
        raise AssertionError("mismatched plan must not reach publication")

    monkeypatch.setattr(storage, "prepare_publication", mismatched_prepare)
    monkeypatch.setattr(storage, "publish_prepared", unexpected_publish)
    rejected = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            dirty_decision=ExitTabDecision.SAVE,
        )
    )

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert rejected.project_session_result is not None
    assert rejected.project_session_result.observation.state.status is ProjectSessionStatus.READY
    assert rejected.project_session_result.observation.state.is_dirty
    assert rejected.error is not None
    assert rejected.error.code.value == "project_session_publication_plan_mismatch"
    assert publish_calls == 0
    assert storage.read_file(target) == source_bytes_before
    assert not storage.remaining_temporaries
    assert pending.continuation.continuation_id not in workspace._pending_close


def test_dirty_close_save_prepare_storage_error_returns_ready_dirty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    target = (tmp_path / "close-save-prepare-error.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    source_bytes_before = storage.read_file(target)
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None

    def fail_prepare(request):
        raise ProjectStorageError(
            ProjectStorageErrorCode.PERMISSION_DENIED,
            "simulated prepare failure",
            ProjectStoragePhase.TEMP_CREATE,
            request.operation_id,
            request.target,
        )

    monkeypatch.setattr(storage, "prepare_publication", fail_prepare)
    rejected = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            dirty_decision=ExitTabDecision.SAVE,
        )
    )

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(rejected.error, ProjectStorageError)
    assert rejected.error.code is ProjectStorageErrorCode.PERMISSION_DENIED
    assert rejected.project_session_result is not None
    assert rejected.project_session_result.observation.state.status is ProjectSessionStatus.READY
    assert rejected.project_session_result.observation.state.is_dirty
    assert storage.read_file(target) == source_bytes_before
    assert not storage.remaining_temporaries
    assert pending.continuation.continuation_id not in workspace._pending_close


def test_dirty_close_save_is_single_flight_against_resume_and_cancel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    target = (tmp_path / "close-save-single-flight.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    request = ContinueWorkspaceLifecycleRequest(
        pending.continuation,
        dirty_decision=ExitTabDecision.SAVE,
    )
    cancel = ContinueWorkspaceLifecycleRequest(
        pending.continuation,
        cancel=True,
    )
    entered = Event()
    release = Event()
    publish_calls = 0
    real_publish = storage.publish_prepared

    def blocking_publish(plan):
        nonlocal publish_calls
        publish_calls += 1
        entered.set()
        if not release.wait(timeout=5):
            raise AssertionError("publication gate was not released")
        return real_publish(plan)

    monkeypatch.setattr(storage, "publish_prepared", blocking_publish)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(workspace.continue_lifecycle, request)
        try:
            assert entered.wait(timeout=5)
            for competing in (request, cancel):
                rejected = workspace.continue_lifecycle(competing)
                assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
                assert isinstance(rejected.error, WorkspaceOperationError)
                assert rejected.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
                assert dict(rejected.error.details) == {"reason": "in_flight"}
        finally:
            release.set()
        committed = future.result(timeout=5)

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert publish_calls == 1
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert dict(replay.error.details) == {"reason": "unknown"}


def test_dirty_close_save_keeps_new_current_tab_unchanged(tmp_path: Path) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    a_target = (tmp_path / "close-save-a.movix").resolve()
    new_project(workspace, a_target, "A")
    new_project(workspace, (tmp_path / "close-save-b.movix").resolve(), "B")
    state = workspace.observe()
    a_tab, b_tab = state.tabs
    switched_to_a = workspace.switch_current_tab(
        SwitchCurrentTabRequest(a_tab.tab_id, state.workspace_revision)
    )
    edit_settings(workspace, switched_to_a.workspace_state.tabs[0], width=1_280)
    a_tab = workspace.observe().tabs[0]
    pending = request_close_tab(workspace, a_tab.tab_id)
    assert pending.continuation is not None
    switched_to_b = workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            b_tab.tab_id,
            pending.workspace_state.workspace_revision,
        )
    )
    b_before = switched_to_b.workspace_state.tabs[1]
    b_session = workspace.get_project_session(
        tab_id=b_before.tab_id,
        session_id=b_before.session_id,
    )
    b_session_before = b_session.observe()

    committed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            dirty_decision=ExitTabDecision.SAVE,
        )
    )

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.workspace_state.current_tab_id == b_tab.tab_id
    assert committed.workspace_state.tabs == (b_before,)
    assert b_session.observe().state == b_session_before.state
    assert b_session.observe().project.to_dict() == b_session_before.project.to_dict()


def test_close_continuation_mismatch_does_not_touch_exact_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "mismatch-close.movix").resolve())
    tab = workspace.observe().tabs[0]
    edit_settings(workspace, tab, width=1_280)
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    pending = request_close_tab(workspace, tab.tab_id)
    assert pending.continuation is not None
    exact = pending.continuation
    mismatched = WorkspaceLifecycleContinuation(
        exact.continuation_id,
        exact.kind,
        exact.operation_id,
        "different-decision",
        exact.workspace_id,
        exact.tab_id,
        exact.session_id,
        exact.expected_tab_revision,
        exact.expected_session_revision,
        exact.runtime_id,
        exact.expected_runtime_revision,
        exact.expected_runtime_generation,
    )
    pending_entry = workspace._pending_close[exact.continuation_id]
    session_before = session.observe()

    session_type = type(session)
    real_cancel_close = session_type._cancel_close

    def unexpected_cancel(exact_session, *args, **kwargs):
        if exact_session is session:
            raise AssertionError("mismatched continuation must not cancel exact session")
        return real_cancel_close(exact_session, *args, **kwargs)

    monkeypatch.setattr(session_type, "_cancel_close", unexpected_cancel)
    rejected = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(mismatched, cancel=True)
    )

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(rejected.error, WorkspaceOperationError)
    assert rejected.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(rejected.error.details) == {"reason": "mismatch"}
    assert rejected.workspace_state == pending.workspace_state
    assert workspace._pending_close[exact.continuation_id] is pending_entry
    session_after = session.observe()
    assert session_after.state == session_before.state
    assert session_after.semantic_snapshot == session_before.semantic_snapshot
    assert session_after.editing == session_before.editing
    assert session_after.project.to_dict() == session_before.project.to_dict()


@pytest.mark.parametrize(
    "allowed",
    (
        (
            CloseTaskAction.WAIT,
            CloseTaskAction.CANCEL,
            CloseTaskAction.RETURN_TO_EDITING,
        ),
        (CloseTaskAction.RETURN_TO_EDITING,),
    ),
)
def test_close_task_decision_accepts_complete_or_subset_allowed(
    allowed: tuple[CloseTaskAction, ...],
) -> None:
    decision = close_task_decision(allowed=allowed)

    assert decision.allowed == allowed
    assert decision.task_observation_id == "task-observation-id"


@pytest.mark.parametrize("decision_kind", ("dirty", "task"))
@pytest.mark.parametrize(
    "field_name",
    ("decision_id", "operation_id", "tab_id", "session_id", "runtime_id"),
)
@pytest.mark.parametrize(
    ("value", "expected_exception"),
    ((7, TypeError), ("", ValueError), ("   ", ValueError)),
)
def test_close_decision_rejects_invalid_correlation_identity(
    tmp_path: Path,
    decision_kind: str,
    field_name: str,
    value: object,
    expected_exception: type[Exception],
) -> None:
    overrides = {field_name: value}

    with pytest.raises(expected_exception):
        if decision_kind == "dirty":
            close_dirty_decision(tmp_path, **overrides)
        else:
            close_task_decision(**overrides)


@pytest.mark.parametrize("decision_kind", ("dirty", "task"))
@pytest.mark.parametrize(
    "field_name",
    (
        "expected_tab_revision",
        "expected_session_revision",
        "expected_runtime_revision",
        "expected_runtime_generation",
    ),
)
@pytest.mark.parametrize("value", (True, -1, "1"))
def test_close_decision_rejects_invalid_correlation_revision(
    tmp_path: Path,
    decision_kind: str,
    field_name: str,
    value: object,
) -> None:
    overrides = {field_name: value}

    with pytest.raises(ValueError):
        if decision_kind == "dirty":
            close_dirty_decision(tmp_path, **overrides)
        else:
            close_task_decision(**overrides)


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    (
        (7, TypeError),
        ("a" * 63, ValueError),
        ("A" * 64, ValueError),
        ("g" * 64, ValueError),
    ),
)
def test_close_dirty_decision_rejects_invalid_semantic_hash(
    tmp_path: Path, value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        close_dirty_decision(tmp_path, semantic_sha256=value)


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    (("C:/project.movix", TypeError), (Path("project.movix"), ValueError)),
)
def test_close_dirty_decision_requires_absolute_path(
    tmp_path: Path, value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        close_dirty_decision(tmp_path, path=value)


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    (
        ([ExitTabDecision.SAVE], TypeError),
        ((), ValueError),
        ((CloseTaskAction.WAIT,), TypeError),
        ((ExitTabDecision.SAVE, ExitTabDecision.SAVE), ValueError),
    ),
)
def test_close_dirty_decision_rejects_invalid_allowed(
    tmp_path: Path, value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        close_dirty_decision(tmp_path, allowed=value)


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    ((7, TypeError), ("", ValueError), ("   ", ValueError)),
)
def test_close_task_decision_rejects_invalid_task_observation_identity(
    value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        close_task_decision(task_observation_id=value)


@pytest.mark.parametrize(
    ("value", "expected_exception"),
    (
        ([CloseTaskAction.WAIT], TypeError),
        ((), ValueError),
        ((ExitTabDecision.SAVE,), TypeError),
        ((CloseTaskAction.CANCEL, CloseTaskAction.CANCEL), ValueError),
    ),
)
def test_close_task_decision_rejects_invalid_allowed(
    value: object, expected_exception: type[Exception]
) -> None:
    with pytest.raises(expected_exception):
        close_task_decision(allowed=value)


def test_new_edit_undo_redo_save_open_is_one_v03_project_chain(tmp_path: Path) -> None:
    target = (tmp_path / "project.movix").resolve()
    workspace = Workspace()

    created = new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    edited = edit_settings(workspace, tab, width=1_280)
    session = workspace.get_project_session(tab_id=tab.tab_id, session_id=tab.session_id)
    after_edit = session.observe()
    undone = session.editing.undo(expected=after_edit.editing.version)
    redone = session.editing.redo(expected=undone.observation.version)
    before_save = session.observe()
    current_tab = workspace.observe().tabs[0]
    saved = workspace.save_project(
        SaveWorkspaceProjectRequest(
            current_tab.tab_id,
            current_tab.session_id,
            current_tab.tab_revision,
            current_tab.session_revision,
            current_tab.project_revision,
        )
    )

    assert created.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert edited.status is ProjectEditStatus.COMMITTED
    assert undone.status is redone.status is ProjectEditStatus.COMMITTED
    assert before_save.state.is_dirty
    assert saved.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert saved.project_session_result is not None
    assert saved.project_session_result.observation.state.project_revision == (
        before_save.state.project_revision
    )
    assert saved.project_session_result.observation.editing.history == (
        before_save.editing.history
    )
    document = json.loads(target.read_text(encoding="utf-8"))
    assert document["schema"] == "movix.project.v0.3"
    assert document["sequence"]["program_settings"]["canvas"]["width_pixels"] == 1_280
    assert Project.load_json(target).to_dict() == session.observe().project.to_dict()

    reopened = Workspace()
    result = reopened.open_project(
        OpenWorkspaceProjectRequest(target, reopened.observe().workspace_revision)
    )
    assert result.status is WorkspaceLifecycleResultStatus.COMMITTED
    reopened_tab = reopened.observe().tabs[0]
    assert reopened_tab.source_kind is DocumentSourceKind.CANONICAL
    assert not reopened_tab.is_dirty


def test_two_tabs_are_unique_and_save_as_cannot_take_an_owned_path(tmp_path: Path) -> None:
    workspace = Workspace()
    first_path = (tmp_path / "a.movix").resolve()
    second_path = (tmp_path / "b.movix").resolve()
    assert new_project(workspace, first_path, "A").status is WorkspaceLifecycleResultStatus.COMMITTED
    assert new_project(workspace, second_path, "B").status is WorkspaceLifecycleResultStatus.COMMITTED
    state = workspace.observe()
    first, second = state.tabs
    assert len({first.tab_id, second.tab_id}) == 2
    assert len({first.session_id, second.session_id}) == 2
    assert len({first.runtime_id, second.runtime_id}) == 2

    edit_settings(workspace, first, width=1_280)
    first = workspace.observe().tabs[0]
    rejected = workspace.save_project_as(
        SaveWorkspaceProjectAsRequest(
            first.tab_id,
            first.session_id,
            second_path,
            True,
            first.tab_revision,
            first.session_revision,
            first.project_revision,
        )
    )
    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert Project.load_json(second_path).name == "B"
    assert workspace.observe().tabs[0].is_dirty


def test_legacy_open_requires_exact_explicit_migration_intent(tmp_path: Path) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    original_source_bytes = source.read_bytes()
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.status is WorkspaceLifecycleResultStatus.PENDING
    assert pending.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    assert pending.decision is not None and pending.continuation is not None

    decision = pending.decision
    completed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            migration_intent=exact_empty_legacy_intent(decision),
        )
    )
    assert completed.status is WorkspaceLifecycleResultStatus.COMMITTED
    tab = workspace.observe().tabs[0]
    assert (
        completed.workspace_state.workspace_revision
        == pending.workspace_state.workspace_revision + 1
    )
    assert completed.workspace_state.current_tab_id == tab.tab_id
    assert len(completed.workspace_state.tabs) == 1
    assert tab.source_kind is DocumentSourceKind.LEGACY
    assert tab.path == source
    assert not tab.is_dirty
    assert workspace._reservations == {}
    assert pending.continuation.continuation_id not in workspace._pending_legacy
    session = workspace.get_project_session(tab_id=tab.tab_id, session_id=tab.session_id)
    assert session.observe().project.sequence.name == "Migrated Sequence"
    assert source.read_bytes() == original_source_bytes


def test_legacy_success_commit_blocks_observer_until_complete_tab(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    continuation = pending.continuation
    request = ContinueWorkspaceLifecycleRequest(
        continuation,
        migration_intent=exact_empty_legacy_intent(pending.decision),
    )
    commit_entered = Event()
    release_commit = Event()
    observer_returned = Event()
    real_consume = workspace_module._StagedProjectSession._consume_for_workspace_commit

    class TrackingLock:
        def __init__(self, lock) -> None:
            self._lock = lock
            self.observer_thread_id = None
            self.observer_attempted = Event()

        def __enter__(self):
            if get_ident() == self.observer_thread_id:
                self.observer_attempted.set()
            self._lock.acquire()
            return self

        def __exit__(self, exc_type, exc_value, traceback) -> bool:
            self._lock.release()
            return False

    tracking_lock = TrackingLock(workspace._lock)
    workspace._lock = tracking_lock

    def blocking_consume(staged, *, operation_id):
        commit_entered.set()
        if not release_commit.wait(timeout=5):
            raise AssertionError("legacy commit test gate was not released")
        return real_consume(staged, operation_id=operation_id)

    def observe_during_commit():
        tracking_lock.observer_thread_id = get_ident()
        try:
            return workspace.observe()
        finally:
            observer_returned.set()

    monkeypatch.setattr(
        workspace_module._StagedProjectSession,
        "_consume_for_workspace_commit",
        blocking_consume,
    )
    with ThreadPoolExecutor(max_workers=2) as executor:
        commit_future = executor.submit(workspace.continue_lifecycle, request)
        try:
            assert commit_entered.wait(timeout=5)
            assert continuation.continuation_id in workspace._pending_legacy
            assert workspace._tabs == []
            assert pending.operation_id in workspace._reservations

            observe_future = executor.submit(observe_during_commit)
            assert tracking_lock.observer_attempted.wait(timeout=5)
            assert not observer_returned.is_set()
        finally:
            release_commit.set()
        committed = commit_future.result(timeout=5)
        observed = observe_future.result(timeout=5)

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert observer_returned.is_set()
    assert observed == committed.workspace_state
    assert observed.workspace_revision == pending.workspace_state.workspace_revision + 1
    assert len(observed.tabs) == 1
    assert observed.current_tab_id == observed.tabs[0].tab_id
    assert observed.operations == ()
    assert continuation.continuation_id not in workspace._pending_legacy
    assert workspace._reservations == {}


def test_legacy_final_guard_consumes_source_bytes_change_after_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    changed_source_bytes = legacy_project_bytes(name="Changed after staging")
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    request = ContinueWorkspaceLifecycleRequest(
        pending.continuation,
        migration_intent=exact_empty_legacy_intent(pending.decision),
    )
    real_migrate = workspace_module.migrate_legacy_project
    real_stage = workspace_module._stage_project_session
    real_discard = workspace_module._StagedProjectSession.discard
    migration_calls = 0
    stage_calls = 0
    discarded = []
    staged_sessions = []

    def count_migration(*args, **kwargs):
        nonlocal migration_calls
        migration_calls += 1
        return real_migrate(*args, **kwargs)

    def stage_then_change_source(*args, **kwargs):
        nonlocal stage_calls
        stage_calls += 1
        staged = real_stage(*args, **kwargs)
        staged_sessions.append(staged)
        source.write_bytes(changed_source_bytes)
        return staged

    def count_discard(staged, *, operation_id):
        discarded.append(staged)
        return real_discard(staged, operation_id=operation_id)

    monkeypatch.setattr(workspace_module, "migrate_legacy_project", count_migration)
    monkeypatch.setattr(workspace_module, "_stage_project_session", stage_then_change_source)
    monkeypatch.setattr(
        workspace_module._StagedProjectSession,
        "discard",
        count_discard,
    )
    rejected = workspace.continue_lifecycle(request)

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(rejected.error, WorkspaceOperationError)
    assert rejected.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(rejected.error.details) == {"reason": "source_bytes_changed"}
    assert (
        rejected.workspace_state.workspace_revision
        == pending.workspace_state.workspace_revision + 1
    )
    assert rejected.workspace_state.tabs == ()
    assert migration_calls == 1
    assert stage_calls == 1
    assert discarded == staged_sessions
    assert len(discarded) == 1
    with pytest.raises(RuntimeError, match="no longer available"):
        discarded[0].session
    assert workspace._reservations == {}
    assert pending.continuation.continuation_id not in workspace._pending_legacy
    assert source.read_bytes() == changed_source_bytes

    before_replay = workspace.observe()
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "unknown"}
    assert replay.workspace_state == before_replay
    assert migration_calls == 1
    assert stage_calls == 1
    assert len(discarded) == 1


def test_legacy_final_guard_consumes_same_bytes_identity_replacement_after_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    replacement = (tmp_path / "replacement.movix").resolve()
    original_source_bytes = legacy_project_bytes()
    source.write_bytes(original_source_bytes)
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    request = ContinueWorkspaceLifecycleRequest(
        pending.continuation,
        migration_intent=exact_empty_legacy_intent(pending.decision),
    )
    baseline_identity = workspace._pending_legacy[
        pending.continuation.continuation_id
    ].identity
    real_migrate = workspace_module.migrate_legacy_project
    real_stage = workspace_module._stage_project_session
    real_discard = workspace_module._StagedProjectSession.discard
    migration_calls = 0
    stage_calls = 0
    discarded = []
    staged_sessions = []

    def count_migration(*args, **kwargs):
        nonlocal migration_calls
        migration_calls += 1
        return real_migrate(*args, **kwargs)

    def stage_then_replace_source(*args, **kwargs):
        nonlocal stage_calls
        stage_calls += 1
        staged = real_stage(*args, **kwargs)
        staged_sessions.append(staged)
        replacement.write_bytes(original_source_bytes)
        replacement.replace(source)
        return staged

    def count_discard(staged, *, operation_id):
        discarded.append(staged)
        return real_discard(staged, operation_id=operation_id)

    monkeypatch.setattr(workspace_module, "migrate_legacy_project", count_migration)
    monkeypatch.setattr(workspace_module, "_stage_project_session", stage_then_replace_source)
    monkeypatch.setattr(
        workspace_module._StagedProjectSession,
        "discard",
        count_discard,
    )
    rejected = workspace.continue_lifecycle(request)

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(rejected.error, WorkspaceOperationError)
    assert rejected.error.code is WorkspaceOperationErrorCode.PATH_IDENTITY_CHANGED
    assert dict(rejected.error.details) == {
        "observation": "before_read",
        "reason": "source_identity_changed",
    }
    assert (
        rejected.workspace_state.workspace_revision
        == pending.workspace_state.workspace_revision + 1
    )
    assert rejected.workspace_state.tabs == ()
    assert migration_calls == 1
    assert stage_calls == 1
    assert discarded == staged_sessions
    assert len(discarded) == 1
    with pytest.raises(RuntimeError, match="no longer available"):
        discarded[0].session
    assert workspace._reservations == {}
    assert pending.continuation.continuation_id not in workspace._pending_legacy
    assert source.read_bytes() == original_source_bytes
    fresh_identity = workspace._identity_port.inspect(
        source, _ProjectPathInspectionPurpose.PREPUBLICATION
    )
    assert fresh_identity.object_key != baseline_identity.object_key

    before_replay = workspace.observe()
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "unknown"}
    assert replay.workspace_state == before_replay
    assert migration_calls == 1
    assert stage_calls == 1
    assert len(discarded) == 1


@pytest.mark.parametrize("mismatch_field", ("mode", "sequence_id", "timeline_id"))
def test_claimed_legacy_decision_mismatch_consumes_operation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mismatch_field: str,
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    decision = pending.decision
    exact_intent = exact_empty_legacy_intent(decision)
    if mismatch_field == "mode":
        mismatched_intent = ProjectMigrationIntent(
            ProjectMigrationMode.USE_EXISTING_GRAPH,
            exact_intent.sequence_id,
            exact_intent.sequence_name,
            exact_intent.timeline_id,
            None,
            exact_intent.program_settings,
        )
    else:
        mismatched_intent = ProjectMigrationIntent(
            exact_intent.mode,
            "different-sequence"
            if mismatch_field == "sequence_id"
            else exact_intent.sequence_id,
            exact_intent.sequence_name,
            "different-timeline"
            if mismatch_field == "timeline_id"
            else exact_intent.timeline_id,
            exact_intent.timeline_name,
            exact_intent.program_settings,
        )
    request = ContinueWorkspaceLifecycleRequest(
        pending.continuation,
        migration_intent=mismatched_intent,
    )
    migration_calls = 0
    stage_calls = 0

    def reject_migration(*args, **kwargs):
        nonlocal migration_calls
        migration_calls += 1
        raise AssertionError("decision mismatch must not enter Core migration")

    def reject_stage(*args, **kwargs):
        nonlocal stage_calls
        stage_calls += 1
        raise AssertionError("decision mismatch must not stage a session")

    monkeypatch.setattr(workspace_module, "migrate_legacy_project", reject_migration)
    monkeypatch.setattr(workspace_module, "_stage_project_session", reject_stage)
    rejected = workspace.continue_lifecycle(request)

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(rejected.error, WorkspaceOperationError)
    assert rejected.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(rejected.error.details) == {"reason": "decision_mismatch"}
    assert (
        rejected.workspace_state.workspace_revision
        == pending.workspace_state.workspace_revision + 1
    )
    assert rejected.workspace_state.tabs == ()
    assert workspace._reservations == {}
    assert pending.continuation.continuation_id not in workspace._pending_legacy
    assert migration_calls == 0
    assert stage_calls == 0

    before_replay = workspace.observe()
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "unknown"}
    assert replay.workspace_state == before_replay
    assert migration_calls == 0
    assert stage_calls == 0


def test_legacy_migration_resume_is_single_flight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    continuation = pending.continuation
    request = ContinueWorkspaceLifecycleRequest(
        continuation,
        migration_intent=exact_empty_legacy_intent(pending.decision),
    )
    migration_entered = Event()
    release_migration = Event()
    migration_calls = 0
    real_migrate = workspace_module.migrate_legacy_project

    def blocking_migrate(*args, **kwargs):
        nonlocal migration_calls
        migration_calls += 1
        migration_entered.set()
        if not release_migration.wait(timeout=5):
            raise AssertionError("migration test gate was not released")
        return real_migrate(*args, **kwargs)

    monkeypatch.setattr(workspace_module, "migrate_legacy_project", blocking_migrate)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first_future = executor.submit(workspace.continue_lifecycle, request)
        try:
            assert migration_entered.wait(timeout=5)
            in_flight_state = workspace.observe()
            in_flight_pending = workspace._pending_legacy[continuation.continuation_id]
            in_flight_reservations = dict(workspace._reservations)

            second = workspace.continue_lifecycle(request)

            assert second.status is WorkspaceLifecycleResultStatus.REJECTED
            assert isinstance(second.error, WorkspaceOperationError)
            assert second.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
            assert dict(second.error.details) == {"reason": "in_flight"}
            assert second.workspace_state == in_flight_state
            assert workspace._pending_legacy[continuation.continuation_id] is in_flight_pending
            assert workspace._reservations == in_flight_reservations
            assert migration_calls == 1
        finally:
            release_migration.set()
        first = first_future.result(timeout=5)

    assert first.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert migration_calls == 1
    assert len(workspace.observe().tabs) == 1
    assert workspace._reservations == {}
    assert continuation.continuation_id not in workspace._pending_legacy

    before_replay = workspace.observe()
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "unknown"}
    assert replay.workspace_state == before_replay
    assert migration_calls == 1


def test_legacy_continuation_mismatch_does_not_touch_exact_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    exact = pending.continuation
    mismatched = WorkspaceLifecycleContinuation(
        exact.continuation_id,
        exact.kind,
        exact.operation_id,
        "different-decision",
    )
    pending_before = workspace._pending_legacy[exact.continuation_id]
    reservations_before = dict(workspace._reservations)
    migration_calls = 0

    def reject_migration(*args, **kwargs):
        nonlocal migration_calls
        migration_calls += 1
        raise AssertionError("mismatched continuation must not enter Core migration")

    monkeypatch.setattr(workspace_module, "migrate_legacy_project", reject_migration)
    rejected = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            mismatched,
            migration_intent=exact_empty_legacy_intent(pending.decision),
        )
    )

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(rejected.error, WorkspaceOperationError)
    assert rejected.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(rejected.error.details) == {"reason": "mismatch"}
    assert rejected.workspace_state == pending.workspace_state
    assert workspace._pending_legacy[exact.continuation_id] is pending_before
    assert workspace._reservations == reservations_before
    assert migration_calls == 0

    cancelled = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(exact, cancel=True)
    )
    assert cancelled.status is WorkspaceLifecycleResultStatus.CANCELLED


def test_legacy_cancel_is_single_flight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.continuation is not None
    continuation = pending.continuation
    request = ContinueWorkspaceLifecycleRequest(continuation, cancel=True)
    start = Barrier(3)
    consume_lock = Lock()
    consume_calls = 0
    real_consume = workspace._consume_pending_legacy

    def counted_consume(*args, **kwargs):
        nonlocal consume_calls
        with consume_lock:
            consume_calls += 1
        return real_consume(*args, **kwargs)

    def cancel_after_barrier():
        start.wait(timeout=5)
        return workspace.continue_lifecycle(request)

    monkeypatch.setattr(workspace, "_consume_pending_legacy", counted_consume)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(cancel_after_barrier) for _ in range(2)]
        start.wait(timeout=5)
        results = [future.result(timeout=5) for future in futures]

    cancelled = [
        result
        for result in results
        if result.status is WorkspaceLifecycleResultStatus.CANCELLED
    ]
    rejected = [
        result
        for result in results
        if result.status is WorkspaceLifecycleResultStatus.REJECTED
    ]
    assert len(cancelled) == 1
    assert len(rejected) == 1
    assert isinstance(rejected[0].error, WorkspaceOperationError)
    assert rejected[0].error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(rejected[0].error.details)["reason"] in {"in_flight", "unknown"}
    assert consume_calls == 1
    assert workspace.observe().workspace_revision == pending.workspace_state.workspace_revision + 1
    assert workspace.observe().tabs == ()
    assert workspace._reservations == {}
    assert continuation.continuation_id not in workspace._pending_legacy

    before_replay = workspace.observe()
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replay.error, WorkspaceOperationError)
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(replay.error.details) == {"reason": "unknown"}
    assert replay.workspace_state == before_replay
    assert consume_calls == 1


def test_retryable_legacy_core_error_restores_available_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    continuation = pending.continuation
    request = ContinueWorkspaceLifecycleRequest(
        continuation,
        migration_intent=exact_empty_legacy_intent(pending.decision),
    )
    reservation_before = dict(workspace._reservations)
    real_migrate = workspace_module.migrate_legacy_project
    migration_calls = 0

    def fail_once(*args, **kwargs):
        nonlocal migration_calls
        migration_calls += 1
        if migration_calls == 1:
            raise ProjectMigrationError(
                ProjectMigrationErrorCode.PARAMETER_INVALID,
                "Correctable migration intent",
                path="intent",
            )
        return real_migrate(*args, **kwargs)

    monkeypatch.setattr(workspace_module, "migrate_legacy_project", fail_once)
    first = workspace.continue_lifecycle(request)

    assert first.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(first.error, ProjectMigrationError)
    assert first.error.code is ProjectMigrationErrorCode.PARAMETER_INVALID
    assert first.workspace_state.workspace_revision == pending.workspace_state.workspace_revision
    restored = workspace._pending_legacy[continuation.continuation_id]
    assert restored.claim_state is workspace_module._PendingLegacyOpenClaimState.AVAILABLE
    assert workspace._reservations == reservation_before
    assert workspace.observe().tabs == ()

    second = workspace.continue_lifecycle(request)

    assert second.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert migration_calls == 2
    assert len(workspace.observe().tabs) == 1
    assert workspace._reservations == {}
    assert continuation.continuation_id not in workspace._pending_legacy


def test_legacy_continuation_consumes_in_place_source_bytes_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    identity_before = source.stat()
    pending_revision = pending.workspace_state.workspace_revision
    migration_calls = 0
    real_migrate = workspace_module.migrate_legacy_project

    def count_migration(*args, **kwargs):
        nonlocal migration_calls
        migration_calls += 1
        return real_migrate(*args, **kwargs)

    monkeypatch.setattr(workspace_module, "migrate_legacy_project", count_migration)
    source.write_bytes(legacy_project_bytes(name="Changed"))
    identity_after = source.stat()
    assert (identity_after.st_dev, identity_after.st_ino) == (
        identity_before.st_dev,
        identity_before.st_ino,
    )

    rejected = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            migration_intent=exact_empty_legacy_intent(pending.decision),
        )
    )

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(rejected.error, WorkspaceOperationError)
    assert rejected.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert dict(rejected.error.details) == {"reason": "source_bytes_changed"}
    assert rejected.workspace_state.tabs == ()
    assert rejected.workspace_state.workspace_revision == pending_revision + 1
    assert migration_calls == 0
    assert workspace._reservations == {}
    assert pending.continuation.continuation_id not in workspace._pending_legacy

    before_replay = workspace.observe()
    replayed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            migration_intent=exact_empty_legacy_intent(pending.decision),
        )
    )
    assert replayed.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(replayed.error, WorkspaceOperationError)
    assert replayed.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert replayed.workspace_state == before_replay
    assert migration_calls == 0


def test_legacy_continuation_consumes_source_identity_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = (tmp_path / "legacy.movix").resolve()
    replacement = (tmp_path / "replacement.movix").resolve()
    source.write_bytes(legacy_project_bytes())
    workspace = Workspace()
    pending = workspace.open_project(
        OpenWorkspaceProjectRequest(source, workspace.observe().workspace_revision)
    )
    assert pending.decision is not None and pending.continuation is not None
    pending_revision = pending.workspace_state.workspace_revision
    baseline_identity = workspace._pending_legacy[
        pending.continuation.continuation_id
    ].identity
    replacement.write_bytes(source.read_bytes())
    replacement.replace(source)
    fresh_identity = workspace._identity_port.inspect(
        source, _ProjectPathInspectionPurpose.PREPUBLICATION
    )
    assert fresh_identity.object_key != baseline_identity.object_key
    migration_calls = 0

    def count_migration(*args, **kwargs):
        nonlocal migration_calls
        migration_calls += 1
        raise AssertionError("stale legacy source must not enter Core migration")

    monkeypatch.setattr(workspace_module, "migrate_legacy_project", count_migration)
    rejected = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            migration_intent=exact_empty_legacy_intent(pending.decision),
        )
    )

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert isinstance(rejected.error, WorkspaceOperationError)
    assert rejected.error.code is WorkspaceOperationErrorCode.PATH_IDENTITY_CHANGED
    assert dict(rejected.error.details) == {
        "observation": "before_read",
        "reason": "source_identity_changed",
    }
    assert rejected.workspace_state.tabs == ()
    assert rejected.workspace_state.workspace_revision == pending_revision + 1
    assert migration_calls == 0
    assert workspace._reservations == {}
    assert pending.continuation.continuation_id not in workspace._pending_legacy


def test_v03_open_reads_and_parses_one_exact_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = (tmp_path / "canonical.movix").resolve()
    creator = Workspace()
    assert new_project(creator, target).status is WorkspaceLifecycleResultStatus.COMMITTED
    real_read_bytes = Path.read_bytes
    target_read_count = 0

    def count_target_read(path: Path) -> bytes:
        nonlocal target_read_count
        if path == target:
            target_read_count += 1
        return real_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", count_target_read)
    workspace = Workspace()
    opened = workspace.open_project(
        OpenWorkspaceProjectRequest(target, workspace.observe().workspace_revision)
    )

    assert opened.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert opened.workspace_state.tabs[0].source_kind is DocumentSourceKind.CANONICAL
    assert target_read_count == 1


def test_explicit_router_target_survives_current_tab_switch(tmp_path: Path) -> None:
    workspace = Workspace()
    new_project(workspace, (tmp_path / "a.movix").resolve(), "A")
    new_project(workspace, (tmp_path / "b.movix").resolve(), "B")
    first, second = workspace.observe().tabs
    edit_settings(workspace, first, width=1_280)
    state = workspace.observe()
    first = state.tabs[0]
    switched = workspace.switch_current_tab(
        SwitchCurrentTabRequest(first.tab_id, state.workspace_revision)
    )
    captured_state = switched.workspace_state
    captured = exact_target(captured_state.tabs[0])
    switched_again = workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            second.tab_id,
            captured_state.workspace_revision,
        )
    )
    router = WorkspaceCommandRouter(workspace)
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "undo-a",
            CommandId.EDIT_UNDO,
            captured_state.workspace_revision,
            target=captured,
        )
    )

    assert switched_again.workspace_state.current_tab_id == second.tab_id
    assert result.status is CommandResultStatus.EXECUTED
    assert result.origin.target == captured
    first_session = workspace.get_project_session(
        tab_id=first.tab_id, session_id=first.session_id
    )
    second_session = workspace.get_project_session(
        tab_id=second.tab_id, session_id=second.session_id
    )
    assert first_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920
    assert second_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920


def _dispatch_router_exit(
    router: WorkspaceCommandRouter,
    workspace: Workspace,
    *,
    invocation_id: str = "router-exit",
):
    state = workspace.observe()
    return router.dispatch(
        WorkspaceCommandInvocation(
            invocation_id,
            CommandId.APPLICATION_EXIT,
            state.workspace_revision,
            payload=ExitWorkspaceRequest(state.workspace_revision),
        )
    )


def _dirty_router_workspace(tmp_path: Path, *, names=("A", "B")):
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    for name in names:
        assert new_project(
            workspace,
            (tmp_path / f"router-{name.lower()}.movix").resolve(),
            name,
        ).status is WorkspaceLifecycleResultStatus.COMMITTED
    for index, tab in enumerate(workspace.observe().tabs, start=1):
        assert edit_settings(
            workspace,
            tab,
            width=1_700 + index,
        ).status is ProjectEditStatus.COMMITTED
    return workspace, storage


def test_unknown_publication_is_quarantined_and_not_retried(tmp_path: Path) -> None:
    storage = _FakePreparedProjectPublicationStorage()
    storage.queue_outcome(
        _ProjectPublicationDisposition.OUTCOME_UNKNOWN,
        publish_on_unknown=True,
    )
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    target = (tmp_path / "unknown.movix").resolve()

    with pytest.raises(WorkspaceInvariantError):
        new_project(workspace, target)

    assert workspace.observe().tabs == ()
    assert len(workspace._quarantined) == 1
    assert workspace._reservations


def test_clean_save_is_no_io_no_op(tmp_path: Path) -> None:
    workspace = Workspace()
    target = (tmp_path / "clean.movix").resolve()
    new_project(workspace, target)
    tab = workspace.observe().tabs[0]
    before = target.read_bytes()
    result = workspace.save_project(
        SaveWorkspaceProjectRequest(
            tab.tab_id,
            tab.session_id,
            tab.tab_revision,
            tab.session_revision,
            tab.project_revision,
        )
    )
    assert result.status is WorkspaceLifecycleResultStatus.NO_OP
    assert target.read_bytes() == before


def _admit_dirty_exit(tmp_path: Path, *, names=("A", "B", "C")):
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    for name in names:
        assert new_project(
            workspace,
            (tmp_path / f"exit-{name.lower()}.movix").resolve(),
            name,
        ).status is WorkspaceLifecycleResultStatus.COMMITTED
    initial = workspace.observe()
    for index, tab in enumerate(initial.tabs[:-1], start=1):
        assert edit_settings(
            workspace,
            tab,
            width=1_920 + index,
        ).status is ProjectEditStatus.COMMITTED
    before = workspace.observe()
    admitted = workspace.exit_workspace(
        ExitWorkspaceRequest(before.workspace_revision)
    )
    return workspace, storage, before, admitted


def _exit_plan(decision: ExitAggregateDecision, choices: dict[str, ExitTabDecision]):
    return ExitWorkspacePlan(
        decision.workspace_id,
        decision.operation_id,
        decision.decision_id,
        tab_items=tuple(
            ExitTabPlanItem(tab.tab_id, tab.session_id, choices[tab.tab_id])
            for tab in decision.tabs
            if tab.is_dirty and tab.lifecycle_dependency is None
        ),
        lifecycle_items=tuple(
            ExitLifecycleDependencyPlanItem(
                tab.tab_id,
                tab.session_id,
                tab.lifecycle_dependency.owner_operation_id,
                ExitLifecycleDependencyAction.WAIT,
            )
            for tab in decision.tabs
            if tab.lifecycle_dependency is not None
        ),
        task_items=(),
    )


def _assert_exit_acceptance_and_observe_closed(workspace, accepted):
    assert accepted.status is WorkspaceLifecycleResultStatus.PENDING
    assert accepted.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    assert accepted.workspace_state.status is workspace_module.WorkspaceStatus.EXITING
    assert accepted.workspace_state.operations[0].phase is (
        WorkspaceOperationPhase.TEARING_DOWN
    )
    assert not accepted.workspace_state.operations[0].cancellable
    delivery = accepted.workspace_state.exit_delivery
    assert delivery.result_status is WorkspaceLifecycleResultStatus.PENDING
    assert delivery.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    assert delivery.continuation is None
    assert not delivery.continuation_claimed

    closed = workspace.observe()
    assert closed.status is workspace_module.WorkspaceStatus.CLOSED
    assert closed.operations == ()
    assert closed.exit_delivery.result_status is (
        WorkspaceLifecycleResultStatus.COMMITTED
    )
    return closed


def test_exit_admission_publishes_complete_aggregate_once(tmp_path: Path) -> None:
    workspace, _storage, before, admitted = _admit_dirty_exit(tmp_path)

    assert admitted.status is WorkspaceLifecycleResultStatus.PENDING
    assert admitted.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    assert admitted.workspace_state.status is workspace_module.WorkspaceStatus.EXIT_PREPARING
    assert admitted.workspace_state.workspace_revision == before.workspace_revision + 1
    assert isinstance(admitted.decision, ExitAggregateDecision)
    assert tuple(tab.display_name for tab in admitted.decision.tabs) == ("A", "B", "C")
    assert tuple(tab.is_dirty for tab in admitted.decision.tabs) == (True, True, False)
    assert tuple(tab.allowed for tab in admitted.decision.tabs) == (
        (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
        (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
        (),
    )
    assert len(admitted.workspace_state.operations) == 1
    operation = admitted.workspace_state.operations[0]
    assert operation.operation_id == admitted.operation_id
    assert operation.kind is WorkspaceOperationKind.EXIT_APPLICATION
    assert operation.phase is WorkspaceOperationPhase.WAITING_FOR_DECISION
    assert operation.cancellable
    assert admitted.workspace_state.exit_delivery == ExitLifecycleDelivery(
        admitted.workspace_state.workspace_id,
        admitted.operation_id,
        admitted.status,
        admitted.pending_kind,
        admitted.decision,
        admitted.continuation,
    )


def test_exit_cancel_is_single_flight_and_has_no_child_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(tmp_path)
    before_cancel = workspace.observe()
    request = ContinueWorkspaceLifecycleRequest(
        admitted.continuation,
        cancel=True,
    )

    def unexpected(*args, **kwargs):
        raise AssertionError("Exit Return must not perform child or storage work")

    monkeypatch.setattr(storage, "prepare_publication", unexpected)
    monkeypatch.setattr(storage, "publish_prepared", unexpected)
    barrier = Barrier(2)

    def cancel():
        barrier.wait()
        return workspace.continue_lifecycle(request)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = tuple(pool.map(lambda _: cancel(), range(2)))

    cancelled = tuple(
        result
        for result in results
        if result.status is WorkspaceLifecycleResultStatus.CANCELLED
    )
    stale = tuple(
        result
        for result in results
        if result.status is WorkspaceLifecycleResultStatus.REJECTED
    )
    assert len(cancelled) == len(stale) == 1
    assert stale[0].error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert cancelled[0].workspace_state.status is workspace_module.WorkspaceStatus.ACTIVE
    assert cancelled[0].workspace_state.workspace_revision == before_cancel.workspace_revision + 1
    assert tuple(tab.is_dirty for tab in cancelled[0].workspace_state.tabs) == (
        True,
        True,
        False,
    )
    revision = workspace.observe().workspace_revision
    replay = workspace.continue_lifecycle(request)
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert workspace.observe().workspace_revision == revision


def test_exit_current_switch_keeps_continuation_fresh_and_gates_mutations(
    tmp_path: Path,
) -> None:
    workspace, _storage, _before, admitted = _admit_dirty_exit(tmp_path)
    state = workspace.observe()
    target = state.tabs[0]
    switched = workspace.switch_current_tab(
        SwitchCurrentTabRequest(target.tab_id, state.workspace_revision)
    )
    assert switched.status is WorkspaceLifecycleResultStatus.COMMITTED

    blocked_new = new_project(
        workspace,
        (tmp_path / "blocked-new.movix").resolve(),
        "Blocked",
    )
    blocked_save = workspace.save_project(
        SaveWorkspaceProjectRequest(
            target.tab_id,
            target.session_id,
            target.tab_revision,
            target.session_revision,
            target.project_revision,
        )
    )
    blocked_close = request_close_tab(workspace, target.tab_id)
    current = workspace.observe()
    blocked_reorder = workspace.reorder_tabs(
        ReorderProjectTabsRequest(
            tuple(reversed(tuple(tab.tab_id for tab in current.tabs))),
            current.workspace_revision,
        )
    )
    second_exit = workspace.exit_workspace(
        ExitWorkspaceRequest(workspace.observe().workspace_revision)
    )
    for result in (
        blocked_new,
        blocked_save,
        blocked_close,
        blocked_reorder,
        second_exit,
    ):
        assert result.status is WorkspaceLifecycleResultStatus.REJECTED
        assert result.error.code is WorkspaceOperationErrorCode.EXIT_IN_PROGRESS

    cancelled = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(admitted.continuation, cancel=True)
    )
    assert cancelled.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert cancelled.workspace_state.current_tab_id == target.tab_id


def test_public_exit_plan_validation_is_retryable_without_side_effects(
    tmp_path: Path,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(tmp_path)
    choices = {
        tab.tab_id: ExitTabDecision.DISCARD
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    valid = _exit_plan(admitted.decision, choices)
    invalid = replace(valid, tab_items=valid.tab_items[:-1])
    revision = workspace.observe().workspace_revision
    temporary_count = len(storage.remaining_temporaries)

    rejected = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=invalid,
        )
    )

    assert rejected.status is WorkspaceLifecycleResultStatus.REJECTED
    assert rejected.error.code is WorkspaceOperationErrorCode.EXIT_PLAN_INVALID
    assert workspace.observe().workspace_revision == revision
    assert len(storage.remaining_temporaries) == temporary_count

    accepted = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=valid,
        )
    )
    _assert_exit_acceptance_and_observe_closed(workspace, accepted)


@pytest.mark.parametrize(
    "choices_by_name",
    (
        {"A": ExitTabDecision.SAVE, "B": ExitTabDecision.DISCARD},
        {"A": ExitTabDecision.SAVE, "B": ExitTabDecision.SAVE},
    ),
)
def test_exit_owned_save_and_discard_complete_once(
    tmp_path: Path,
    choices_by_name: dict[str, ExitTabDecision],
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(tmp_path)
    sessions = {
        tab.display_name: workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        for tab in admitted.decision.tabs
    }
    choices = {
        tab.tab_id: choices_by_name[tab.display_name]
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }

    accepted = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(admitted.decision, choices),
        )
    )

    closed = _assert_exit_acceptance_and_observe_closed(workspace, accepted)
    assert closed.tabs == ()
    assert closed.current_tab_id is None
    assert workspace._lifecycle_operations == {}
    for name, session in sessions.items():
        terminal = session.observe().state
        assert terminal.status is ProjectSessionStatus.CLOSED
        assert terminal.is_dirty is (
            name == "B" and choices_by_name["B"] is ExitTabDecision.DISCARD
        )
    for tab in admitted.decision.tabs:
        if tab.is_dirty and choices[tab.tab_id] is ExitTabDecision.SAVE:
            assert storage.read_file(tab.path)


def test_exit_partial_save_failure_replaces_plan_and_never_resaves_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(tmp_path)
    storage.queue_outcome(_ProjectPublicationDisposition.PUBLISHED)
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    calls: list[Path] = []
    real_prepare = storage.prepare_publication

    def record_prepare(request):
        calls.append(request.target)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", record_prepare)
    choices = {
        tab.tab_id: ExitTabDecision.SAVE
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    failed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(admitted.decision, choices),
        )
    )

    assert failed.status is WorkspaceLifecycleResultStatus.PENDING
    assert failed.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    assert failed.error is not None
    assert failed.project_session_result is not None
    assert failed.project_session_result.error == failed.error
    a, b, c = failed.decision.tabs
    assert (a.is_dirty, b.is_dirty, c.is_dirty) == (False, True, False)
    assert len(calls) == 2
    assert calls == [a.path, b.path]

    retry = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            failed.continuation,
            exit_plan=_exit_plan(
                failed.decision,
                {b.tab_id: ExitTabDecision.SAVE},
            ),
        )
    )
    _assert_exit_acceptance_and_observe_closed(workspace, retry)
    assert calls == [a.path, b.path, b.path]


def test_exit_partial_save_return_preserves_completed_save(tmp_path: Path) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(tmp_path)
    storage.queue_outcome(_ProjectPublicationDisposition.PUBLISHED)
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    choices = {
        tab.tab_id: ExitTabDecision.SAVE
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    failed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(admitted.decision, choices),
        )
    )
    cancelled = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(failed.continuation, cancel=True)
    )

    assert cancelled.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert cancelled.workspace_state.status is workspace_module.WorkspaceStatus.ACTIVE
    assert tuple(tab.is_dirty for tab in cancelled.workspace_state.tabs) == (
        False,
        True,
        False,
    )
    assert storage.read_file(cancelled.workspace_state.tabs[0].path)


def test_exit_owner_freshness_change_consumes_old_token_and_replaces_decision(
    tmp_path: Path,
) -> None:
    workspace, _storage, _before, admitted = _admit_dirty_exit(tmp_path)
    changed_tab = admitted.workspace_state.tabs[0]
    assert edit_settings(
        workspace,
        changed_tab,
        width=2_047,
    ).status is ProjectEditStatus.COMMITTED
    choices = {
        tab.tab_id: ExitTabDecision.DISCARD
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    before = workspace.observe().workspace_revision

    replacement = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(admitted.decision, choices),
        )
    )

    assert replacement.status is WorkspaceLifecycleResultStatus.PENDING
    assert replacement.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    assert replacement.decision.decision_id != admitted.decision.decision_id
    assert replacement.workspace_state.workspace_revision == before + 1
    assert replacement.workspace_state.exit_delivery.decision == replacement.decision
    assert (
        replacement.workspace_state.exit_delivery.continuation
        == replacement.continuation
    )
    revision = workspace.observe().workspace_revision
    replay = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(admitted.decision, choices),
        )
    )
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
    assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert replay.workspace_state.exit_delivery == (
        replacement.workspace_state.exit_delivery
    )
    assert workspace.observe().workspace_revision == revision


def test_exit_legacy_save_publishes_save_as_required_replacement(
    tmp_path: Path,
) -> None:
    target = (tmp_path / "exit-legacy.movix").resolve()
    target.write_bytes(legacy_project_bytes(name="Legacy Exit"))
    workspace = Workspace()
    opened = workspace.open_project(
        OpenWorkspaceProjectRequest(target, workspace.observe().workspace_revision)
    )
    migrated = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            opened.continuation,
            migration_intent=exact_empty_legacy_intent(opened.decision),
        )
    )
    assert migrated.status is WorkspaceLifecycleResultStatus.COMMITTED
    tab = workspace.observe().tabs[0]
    assert edit_settings(workspace, tab, width=1_777).status is ProjectEditStatus.COMMITTED
    admitted = workspace.exit_workspace(
        ExitWorkspaceRequest(workspace.observe().workspace_revision)
    )
    dirty = next(tab for tab in admitted.decision.tabs if tab.is_dirty)

    failed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(
                admitted.decision,
                {dirty.tab_id: ExitTabDecision.SAVE},
            ),
        )
    )

    assert failed.status is WorkspaceLifecycleResultStatus.PENDING
    assert failed.error.code is ProjectSessionErrorCode.SAVE_AS_REQUIRED
    assert failed.project_session_result.error == failed.error
    replacement_tab = failed.decision.tabs[0]
    assert replacement_tab.is_dirty
    assert replacement_tab.allowed == (
        ExitTabDecision.SAVE,
        ExitTabDecision.DISCARD,
    )


def test_exit_save_prepare_failure_returns_typed_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(tmp_path)
    first_dirty = next(tab for tab in admitted.decision.tabs if tab.is_dirty)

    def fail_prepare(request):
        raise ProjectStorageError(
            ProjectStorageErrorCode.PERMISSION_DENIED,
            "simulated Exit Save prepare failure",
            ProjectStoragePhase.TEMP_CREATE,
            request.operation_id,
            request.target,
        )

    monkeypatch.setattr(storage, "prepare_publication", fail_prepare)
    choices = {
        tab.tab_id: (
            ExitTabDecision.SAVE
            if tab.tab_id == first_dirty.tab_id
            else ExitTabDecision.DISCARD
        )
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    failed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(admitted.decision, choices),
        )
    )

    assert failed.status is WorkspaceLifecycleResultStatus.PENDING
    assert isinstance(failed.error, ProjectStorageError)
    assert failed.error.code is ProjectStorageErrorCode.PERMISSION_DENIED
    assert failed.project_session_result is not None
    assert failed.project_session_result.error == failed.error
    assert failed.decision.tabs[0].is_dirty


def test_exit_unknown_publication_quarantines_and_forbids_return(
    tmp_path: Path,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(tmp_path)
    storage.queue_outcome(
        _ProjectPublicationDisposition.OUTCOME_UNKNOWN,
        publish_on_unknown=True,
    )
    first_dirty = next(tab for tab in admitted.decision.tabs if tab.is_dirty)
    choices = {
        tab.tab_id: (
            ExitTabDecision.SAVE
            if tab.tab_id == first_dirty.tab_id
            else ExitTabDecision.DISCARD
        )
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }

    with pytest.raises(WorkspaceInvariantError):
        workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(admitted.decision, choices),
            )
        )

    assert len(workspace._quarantined) == 1
    returned = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(admitted.continuation, cancel=True)
    )
    assert returned.status is WorkspaceLifecycleResultStatus.REJECTED
    assert returned.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert workspace.observe().status is workspace_module.WorkspaceStatus.EXIT_PREPARING


def _workspace_with_two_dirty_tabs(tmp_path: Path):
    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    for name in ("A", "B"):
        assert new_project(
            workspace,
            (tmp_path / f"dependency-{name.lower()}.movix").resolve(),
            name,
        ).status is WorkspaceLifecycleResultStatus.COMMITTED
    initial = workspace.observe()
    for index, tab in enumerate(initial.tabs, start=1):
        assert edit_settings(
            workspace,
            tab,
            width=1_850 + index,
        ).status is ProjectEditStatus.COMMITTED
    return workspace, storage


def test_exit_waits_for_existing_save_and_reuses_its_terminal_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    before_save = workspace.observe()
    a = before_save.tabs[0]
    entered = Event()
    release = Event()
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        entered.set()
        assert release.wait(timeout=5)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(workspace.save_project, request)
        assert entered.wait(timeout=5)
        saving = workspace.observe()
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(saving.workspace_revision)
        )
        a_exit, b_exit = admitted.decision.tabs
        assert a_exit.lifecycle_dependency is not None
        assert a_exit.lifecycle_dependency.owner_operation_id == saving.tabs[0].operation_id
        assert a_exit.allowed == ()
        plan = _exit_plan(
            admitted.decision,
            {b_exit.tab_id: ExitTabDecision.DISCARD},
        )
        waiting = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=plan,
            )
        )
        assert waiting.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        assert waiting.continuation is not None
        release.set()
        saved = future.result(timeout=5)

    assert saved.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert saved.workspace_state.status is workspace_module.WorkspaceStatus.EXITING
    assert saved.workspace_state.exit_delivery.pending_kind is (
        WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    )
    assert workspace.observe().status is workspace_module.WorkspaceStatus.CLOSED
    replay = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(waiting.continuation, cancel=True)
    )
    assert replay.status is WorkspaceLifecycleResultStatus.REJECTED


def test_exit_return_while_existing_save_waits_does_not_cancel_save(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a = workspace.observe().tabs[0]
    entered = Event()
    release = Event()
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        entered.set()
        assert release.wait(timeout=5)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(workspace.save_project, request)
        assert entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b = admitted.decision.tabs[1]
        waiting = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b.tab_id: ExitTabDecision.DISCARD},
                ),
            )
        )
        returned = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(waiting.continuation, cancel=True)
        )
        assert returned.status is WorkspaceLifecycleResultStatus.CANCELLED
        assert returned.workspace_state.status is workspace_module.WorkspaceStatus.ACTIVE
        release.set()
        saved = future.result(timeout=5)

    assert saved.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert tuple(tab.is_dirty for tab in saved.workspace_state.tabs) == (False, True)


def test_existing_save_failure_publishes_fresh_exit_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    a = workspace.observe().tabs[0]
    entered = Event()
    release = Event()
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        entered.set()
        assert release.wait(timeout=5)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(workspace.save_project, request)
        assert entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b = admitted.decision.tabs[1]
        waiting = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b.tab_id: ExitTabDecision.DISCARD},
                ),
            )
        )
        release.set()
        failed = future.result(timeout=5)

    assert failed.status is WorkspaceLifecycleResultStatus.REJECTED
    fresh = workspace.observe()
    assert fresh.status is workspace_module.WorkspaceStatus.EXIT_PREPARING
    assert failed.workspace_state == fresh
    assert fresh.exit_delivery.pending_kind is (
        WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    )
    assert tuple(tab.is_dirty for tab in fresh.exit_delivery.decision.tabs) == (
        True,
        True,
    )
    old_replay = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(waiting.continuation, cancel=True)
    )
    assert old_replay.status is WorkspaceLifecycleResultStatus.REJECTED


def test_exit_waits_for_existing_close_without_migrating_its_ledger(
    tmp_path: Path,
) -> None:
    workspace, _storage = _workspace_with_two_dirty_tabs(tmp_path)
    state = workspace.observe()
    a = state.tabs[0]
    original_close = request_close_tab(workspace, a.tab_id)
    assert original_close.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    admitted = workspace.exit_workspace(
        ExitWorkspaceRequest(workspace.observe().workspace_revision)
    )
    a_exit, b_exit = admitted.decision.tabs
    assert a_exit.lifecycle_dependency is not None
    assert a_exit.lifecycle_dependency.operation_kind is WorkspaceOperationKind.CLOSE_TAB
    waiting = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(
                admitted.decision,
                {b_exit.tab_id: ExitTabDecision.DISCARD},
            ),
        )
    )
    assert waiting.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL

    closed = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            original_close.continuation,
            dirty_decision=ExitTabDecision.DISCARD,
        )
    )

    assert closed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert closed.workspace_state.status is workspace_module.WorkspaceStatus.EXITING
    assert closed.workspace_state.exit_delivery.pending_kind is (
        WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    )
    assert workspace.observe().status is workspace_module.WorkspaceStatus.CLOSED
    assert workspace._pending_close == {}


def test_exit_waits_for_existing_save_as_and_uses_final_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a = workspace.observe().tabs[0]
    target = (tmp_path / "dependency-save-as.movix").resolve()
    entered = Event()
    release = Event()
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        entered.set()
        assert release.wait(timeout=5)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    request = SaveWorkspaceProjectAsRequest(
        tab_id=a.tab_id,
        session_id=a.session_id,
        target=target,
        replace_existing=False,
        expected_tab_revision=a.tab_revision,
        expected_session_revision=a.session_revision,
        expected_project_revision=a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(workspace.save_project_as, request)
        assert entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        a_exit, b_exit = admitted.decision.tabs
        assert (
            a_exit.lifecycle_dependency.operation_kind
            is WorkspaceOperationKind.SAVE_PROJECT_AS
        )
        waiting = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.DISCARD},
                ),
            )
        )
        assert waiting.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        release.set()
        saved = future.result(timeout=5)

    assert saved.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert saved.workspace_state.status is workspace_module.WorkspaceStatus.EXITING
    assert workspace.observe().status is workspace_module.WorkspaceStatus.CLOSED
    assert storage.read_file(target)


def test_existing_save_unknown_quarantines_waiting_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    storage.queue_outcome(
        _ProjectPublicationDisposition.OUTCOME_UNKNOWN,
        publish_on_unknown=True,
    )
    a = workspace.observe().tabs[0]
    entered = Event()
    release = Event()
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        entered.set()
        assert release.wait(timeout=5)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(workspace.save_project, request)
        assert entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b = admitted.decision.tabs[1]
        waiting = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b.tab_id: ExitTabDecision.DISCARD},
                ),
            )
        )
        release.set()
        with pytest.raises(WorkspaceInvariantError):
            future.result(timeout=5)

    quarantined = workspace.observe()
    assert quarantined.exit_delivery is None
    assert all(
        operation.kind is not WorkspaceOperationKind.EXIT_APPLICATION
        for operation in quarantined.operations
    )
    returned = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(waiting.continuation, cancel=True)
    )
    assert returned.status is WorkspaceLifecycleResultStatus.REJECTED
    assert workspace.observe().status is workspace_module.WorkspaceStatus.EXIT_PREPARING


@pytest.mark.parametrize("tab_count", (0, 2))
def test_clean_or_empty_exit_never_constructs_an_empty_decision(
    tmp_path: Path,
    tab_count: int,
) -> None:
    workspace = Workspace()
    for index in range(tab_count):
        assert new_project(
            workspace,
            (tmp_path / f"clean-exit-{index}.movix").resolve(),
            f"Clean {index}",
        ).status is WorkspaceLifecycleResultStatus.COMMITTED
    before = workspace.observe()

    result = workspace.exit_workspace(
        ExitWorkspaceRequest(before.workspace_revision)
    )

    assert result.decision is None
    assert result.continuation is None
    if tab_count == 0:
        assert result.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert result.pending_kind is None
        assert result.workspace_state.status is workspace_module.WorkspaceStatus.CLOSED
        assert result.workspace_state.workspace_revision == before.workspace_revision + 1
    else:
        assert result.status is WorkspaceLifecycleResultStatus.PENDING
        assert result.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        assert result.workspace_state.status is workspace_module.WorkspaceStatus.EXITING
        assert tuple(tab.tab_id for tab in result.workspace_state.tabs) == tuple(
            tab.tab_id for tab in before.tabs
        )
        assert result.workspace_state.workspace_revision == before.workspace_revision + 1
    closed = workspace.observe()
    assert closed.status is workspace_module.WorkspaceStatus.CLOSED
    assert closed.tabs == ()
    assert closed.current_tab_id is None
    assert closed.operations == ()
    assert closed.workspace_revision == before.workspace_revision + 1 + 3 * tab_count + (
        0 if tab_count == 0 else 1
    )


def test_exit_keeps_every_tab_identity_until_all_children_are_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, _storage, before, admitted = _admit_dirty_exit(tmp_path)
    original_ids = tuple(tab.tab_id for tab in before.tabs)
    session_type = type(workspace._tabs[0].session)
    real_terminal = session_type._commit_close_state
    terminal_snapshots: list[tuple[str, ...]] = []

    def capture_terminal(exact_session, *args, **kwargs):
        result = real_terminal(exact_session, *args, **kwargs)
        terminal_snapshots.append(tuple(tab.tab_id for tab in workspace._tabs))
        return result

    monkeypatch.setattr(session_type, "_commit_close_state", capture_terminal)
    choices = {
        tab.tab_id: ExitTabDecision.DISCARD
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    accepted = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(admitted.decision, choices),
        )
    )

    closed = _assert_exit_acceptance_and_observe_closed(workspace, accepted)
    assert terminal_snapshots == [original_ids] * len(original_ids)
    assert closed.tabs == ()
    assert closed.current_tab_id is None
    assert closed.workspace_revision == (
        before.workspace_revision + 13
    )


def test_exit_execution_delivery_is_public_before_storage_prepare(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(
        tmp_path,
        names=("A", "B", "C"),
    )
    entered = Event()
    release = Event()
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        entered.set()
        assert release.wait(timeout=5)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    choices = {
        tab.tab_id: (
            ExitTabDecision.SAVE
            if tab.display_name == "A"
            else ExitTabDecision.DISCARD
        )
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(admitted.decision, choices),
            ),
        )
        assert entered.wait(timeout=5)
        preparing = workspace.observe()
        delivery = preparing.exit_delivery
        assert isinstance(delivery, ExitLifecycleDelivery)
        assert delivery.result_status is WorkspaceLifecycleResultStatus.PENDING
        assert (
            delivery.pending_kind
            is WorkspaceLifecyclePendingKind.EXIT_EXECUTION
        )
        assert delivery.decision is None
        assert delivery.continuation is not None
        assert delivery.continuation != admitted.continuation
        assert not delivery.continuation_claimed
        assert preparing.operations[0].phase is WorkspaceOperationPhase.PREPARING
        assert preparing.tabs[0].status is ProjectTabStatus.SAVING
        assert preparing.operations[0].cancellable
        assert (
            preparing.workspace_revision
            == admitted.workspace_state.workspace_revision + 2
        )
        assert workspace.observe() == preparing

        replay_revision = preparing.workspace_revision
        replay = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                cancel=True,
            )
        )
        assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
        assert replay.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
        assert replay.workspace_state.exit_delivery == delivery
        assert replay.workspace_state.workspace_revision == replay_revision
        release.set()
        accepted = future.result(timeout=5)

    _assert_exit_acceptance_and_observe_closed(workspace, accepted)


def test_exit_publish_phase_and_deferred_return_complete_exact_save(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(
        tmp_path,
        names=("A", "B", "C"),
    )
    entered = Event()
    release = Event()
    real_publish = storage.publish_prepared

    def blocking_publish(plan):
        entered.set()
        assert release.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "publish_prepared", blocking_publish)
    choices = {
        tab.tab_id: ExitTabDecision.SAVE
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(admitted.decision, choices),
            ),
        )
        assert entered.wait(timeout=5)
        publishing = workspace.observe()
        delivery = publishing.exit_delivery
        assert delivery.pending_kind is WorkspaceLifecyclePendingKind.EXIT_EXECUTION
        assert publishing.operations[0].phase is WorkspaceOperationPhase.PUBLISHING
        assert publishing.tabs[0].status is ProjectTabStatus.SAVING
        assert (
            publishing.workspace_revision
            == admitted.workspace_state.workspace_revision + 3
        )
        assert workspace.observe() == publishing

        returned = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                delivery.continuation,
                cancel=True,
            )
        )
        assert returned.status is WorkspaceLifecycleResultStatus.PENDING
        assert not returned.workspace_state.operations[0].cancellable
        assert returned.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        assert returned.continuation is None
        claimed_delivery = returned.workspace_state.exit_delivery
        assert claimed_delivery.continuation is None
        assert claimed_delivery.continuation_claimed
        assert returned.workspace_state.operations[0].phase is (
            WorkspaceOperationPhase.PUBLISHING
        )
        assert (
            returned.workspace_state.workspace_revision
            == publishing.workspace_revision + 1
        )

        release.set()
        cancelled = future.result(timeout=5)

    assert cancelled.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert cancelled.workspace_state.status is workspace_module.WorkspaceStatus.ACTIVE
    assert cancelled.workspace_state.exit_delivery is None
    assert tuple(tab.is_dirty for tab in cancelled.workspace_state.tabs) == (
        False,
        True,
        False,
    )
    assert (
        cancelled.workspace_state.workspace_revision
        == returned.workspace_state.workspace_revision + 1
    )


def test_quiescent_return_between_saves_fans_out_same_cancelled_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, _storage, _before, admitted = _admit_dirty_exit(
        tmp_path,
        names=("A", "B", "C"),
    )
    a_tab, b_tab, _clean_tab = workspace.observe().tabs
    b_session = workspace.get_project_session(
        tab_id=b_tab.tab_id,
        session_id=b_tab.session_id,
    )
    session_type = type(b_session)
    real_freeze = session_type._freeze_save_candidate
    entered = Event()
    release = Event()

    def blocking_second_freeze(exact_session, *args, **kwargs):
        if exact_session is b_session:
            entered.set()
            assert release.wait(timeout=5)
        return real_freeze(exact_session, *args, **kwargs)

    monkeypatch.setattr(session_type, "_freeze_save_candidate", blocking_second_freeze)
    choices = {
        tab.tab_id: ExitTabDecision.SAVE
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(admitted.decision, choices),
            ),
        )
        assert entered.wait(timeout=5)
        between = workspace.observe()
        assert tuple(tab.is_dirty for tab in between.tabs) == (False, True, False)
        assert between.tabs[0].tab_id == a_tab.tab_id
        assert between.tabs[1].status is ProjectTabStatus.READY
        execution = between.exit_delivery.continuation
        returned = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(execution, cancel=True)
        )
        assert returned.status is WorkspaceLifecycleResultStatus.CANCELLED
        assert returned.workspace_state.workspace_revision == between.workspace_revision + 1
        release.set()
        plan_result = future.result(timeout=5)

    assert plan_result is returned
    assert plan_result.workspace_state.tabs[1].tab_id == b_tab.tab_id
    assert plan_result.workspace_state.tabs[1].is_dirty
    replay_revision = workspace.observe().workspace_revision
    for token in (admitted.continuation, execution):
        replay = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(token, cancel=True)
        )
        assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
        assert replay.workspace_state.workspace_revision == replay_revision


def test_exit_wait_reuses_execution_return_identity_after_child_save(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a, _b = workspace.observe().tabs
    existing_entered = Event()
    release_existing = Event()
    prepare_calls = 0
    execution_snapshots = []
    real_prepare = storage.prepare_publication

    def staged_prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        if prepare_calls == 1:
            existing_entered.set()
            assert release_existing.wait(timeout=5)
        else:
            execution_snapshots.append(workspace.observe())
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", staged_prepare)
    existing_request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        existing_future = pool.submit(workspace.save_project, existing_request)
        assert existing_entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b_exit = admitted.decision.tabs[1]
        waiting = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            )
        )
        preparing_delivery = execution_snapshots[0].exit_delivery
        assert preparing_delivery.pending_kind is (
            WorkspaceLifecyclePendingKind.EXIT_EXECUTION
        )
        assert waiting.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        assert waiting.workspace_state.operations[0].cancellable
        assert waiting.continuation == preparing_delivery.continuation
        assert waiting.workspace_state.exit_delivery.continuation == (
            preparing_delivery.continuation
        )
        assert waiting.workspace_state.operations[0].phase is (
            WorkspaceOperationPhase.WAITING_FOR_TASK
        )
        assert waiting.workspace_state.workspace_revision == (
            execution_snapshots[0].workspace_revision + 2
        )
        release_existing.set()
        existing = existing_future.result(timeout=5)

    assert existing.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert existing.workspace_state.status is workspace_module.WorkspaceStatus.EXITING
    assert existing.workspace_state.exit_delivery.pending_kind is (
        WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    )
    assert workspace.observe().status is workspace_module.WorkspaceStatus.CLOSED


def test_existing_save_terminal_keeps_exit_owned_save_and_delivery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a, _b = workspace.observe().tabs
    existing_entered = Event()
    release_existing = Event()
    exit_publish_entered = Event()
    release_exit_publish = Event()
    prepare_calls = 0
    publish_calls = 0
    real_prepare = storage.prepare_publication
    real_publish = storage.publish_prepared

    def staged_prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        if prepare_calls == 1:
            existing_entered.set()
            assert release_existing.wait(timeout=5)
        return real_prepare(request)

    def staged_publish(plan):
        nonlocal publish_calls
        publish_calls += 1
        if publish_calls == 1:
            exit_publish_entered.set()
            assert release_exit_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "prepare_publication", staged_prepare)
    monkeypatch.setattr(storage, "publish_prepared", staged_publish)
    existing_request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        existing_future = pool.submit(workspace.save_project, existing_request)
        assert existing_entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b_exit = admitted.decision.tabs[1]
        plan_future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            ),
        )
        assert exit_publish_entered.wait(timeout=5)
        publishing = workspace.observe()
        execution_token = publishing.exit_delivery.continuation
        release_existing.set()
        existing = existing_future.result(timeout=5)
        assert existing.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert existing.workspace_state.status is (
            workspace_module.WorkspaceStatus.EXIT_PREPARING
        )
        assert existing.workspace_state.tabs[0].is_dirty is False
        assert existing.workspace_state.tabs[1].status is ProjectTabStatus.SAVING
        assert existing.workspace_state.exit_delivery.continuation == execution_token
        assert existing.workspace_state.operations[0].phase is (
            WorkspaceOperationPhase.PUBLISHING
        )
        release_exit_publish.set()
        completed = plan_future.result(timeout=5)

    _assert_exit_acceptance_and_observe_closed(workspace, completed)


def test_discard_only_return_and_exiting_acceptance_compete_on_execution_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, _storage, _before, admitted = _admit_dirty_exit(
        tmp_path,
        names=("A", "B"),
    )
    choices = {
        tab.tab_id: ExitTabDecision.DISCARD
        for tab in admitted.decision.tabs
        if tab.is_dirty
    }
    acceptance_entered = Event()
    release_acceptance = Event()
    real_accept = workspace._accept_and_complete_exit

    def delayed_accept(*args, **kwargs):
        acceptance_entered.set()
        assert release_acceptance.wait(timeout=5)
        return real_accept(*args, **kwargs)

    monkeypatch.setattr(workspace, "_accept_and_complete_exit", delayed_accept)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(admitted.decision, choices),
            ),
        )
        assert acceptance_entered.wait(timeout=5)
        boundary = workspace.observe()
        assert boundary.operations[0].phase is WorkspaceOperationPhase.PREPARING
        assert boundary.exit_delivery.pending_kind is (
            WorkspaceLifecyclePendingKind.EXIT_EXECUTION
        )
        returned = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                boundary.exit_delivery.continuation,
                cancel=True,
            )
        )
        assert returned.status is WorkspaceLifecycleResultStatus.CANCELLED
        assert returned.workspace_state.status is workspace_module.WorkspaceStatus.ACTIVE
        assert tuple(tab.is_dirty for tab in returned.workspace_state.tabs) == (
            True,
            False,
        )
        release_acceptance.set()
        plan_result = future.result(timeout=5)

    assert plan_result is returned

    second_workspace, _storage, _before, second_admitted = _admit_dirty_exit(
        tmp_path,
        names=("C", "D"),
    )
    second_choices = {
        tab.tab_id: ExitTabDecision.DISCARD
        for tab in second_admitted.decision.tabs
        if tab.is_dirty
    }
    teardown_entered = Event()
    release_teardown = Event()
    real_complete = second_workspace._complete_exit
    real_accept = second_workspace._accept_and_complete_exit
    execution_tokens = []

    def capture_acceptance(continuation, claimed):
        execution_tokens.append(claimed.execution_continuation)
        return real_accept(continuation, claimed)

    def delayed_complete(operation_id):
        teardown_entered.set()
        assert release_teardown.wait(timeout=5)
        return real_complete(operation_id)

    monkeypatch.setattr(second_workspace, "_complete_exit", delayed_complete)
    monkeypatch.setattr(
        second_workspace,
        "_accept_and_complete_exit",
        capture_acceptance,
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            second_workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                second_admitted.continuation,
                exit_plan=_exit_plan(second_admitted.decision, second_choices),
            ),
        )
        assert teardown_entered.wait(timeout=5)
        exiting = second_workspace.observe()
        assert exiting.status is workspace_module.WorkspaceStatus.EXITING
        assert exiting.exit_delivery.pending_kind is (
            WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        )
        assert exiting.exit_delivery.continuation is None
        assert not exiting.exit_delivery.continuation_claimed
        revision = exiting.workspace_revision
        stale = second_workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                execution_tokens[0],
                cancel=True,
            )
        )
        assert stale.status is WorkspaceLifecycleResultStatus.REJECTED
        assert stale.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
        assert stale.workspace_state.workspace_revision == revision
        release_teardown.set()
        committed = future.result(timeout=5)

    assert committed.workspace_state == exiting
    _assert_exit_acceptance_and_observe_closed(second_workspace, committed)


@pytest.mark.parametrize("close_success", (False, True))
def test_existing_close_terminal_during_exit_save_keeps_original_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    close_success: bool,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a, _b = workspace.observe().tabs
    close = request_close_tab(workspace, a.tab_id)
    assert close.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    publish_entered = Event()
    release_publish = Event()
    real_publish = storage.publish_prepared

    def blocking_publish(plan):
        publish_entered.set()
        assert release_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "publish_prepared", blocking_publish)
    admitted = workspace.exit_workspace(
        ExitWorkspaceRequest(workspace.observe().workspace_revision)
    )
    b_exit = admitted.decision.tabs[1]
    with ThreadPoolExecutor(max_workers=1) as pool:
        plan_future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            ),
        )
        assert publish_entered.wait(timeout=5)
        execution = workspace.observe().exit_delivery.continuation
        original = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                close.continuation,
                dirty_decision=(
                    ExitTabDecision.DISCARD if close_success else None
                ),
                cancel=not close_success,
            )
        )
        assert original.status is (
            WorkspaceLifecycleResultStatus.COMMITTED
            if close_success
            else WorkspaceLifecycleResultStatus.CANCELLED
        )
        assert original.operation_id == close.operation_id
        assert original.workspace_state.tabs[-1].status is ProjectTabStatus.SAVING
        assert original.workspace_state.exit_delivery.continuation == execution
        assert original.workspace_state.operations[-1].phase is (
            WorkspaceOperationPhase.PUBLISHING
        )
        if close_success:
            assert all(tab.tab_id != a.tab_id for tab in original.workspace_state.tabs)
        else:
            assert any(tab.tab_id == a.tab_id for tab in original.workspace_state.tabs)
        release_publish.set()
        exit_result = plan_future.result(timeout=5)

    if close_success:
        _assert_exit_acceptance_and_observe_closed(workspace, exit_result)
    else:
        assert exit_result.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
        assert any(tab.tab_id == a.tab_id for tab in exit_result.decision.tabs)


def test_exit_delivery_and_result_constructors_reject_unlisted_matrix(
    tmp_path: Path,
) -> None:
    workspace, _storage, _before, admitted = _admit_dirty_exit(
        tmp_path,
        names=("A", "B"),
    )
    delivery = admitted.workspace_state.exit_delivery
    assert isinstance(delivery, ExitLifecycleDelivery)
    with pytest.raises(ValueError, match="only supports PENDING or COMMITTED"):
        replace(
            delivery,
            result_status=WorkspaceLifecycleResultStatus.CANCELLED,
            pending_kind=None,
            decision=None,
            continuation=None,
        )
    with pytest.raises(ValueError, match="continuation cannot be claimed"):
        replace(delivery, continuation_claimed=True)
    with pytest.raises(ValueError, match="delivery-only"):
        WorkspaceLifecycleResult(
            WorkspaceLifecycleResultStatus.PENDING,
            admitted.operation_id,
            admitted.workspace_state,
            pending_kind=WorkspaceLifecyclePendingKind.EXIT_EXECUTION,
            continuation=admitted.continuation,
        )
    impossible_wait = ExitLifecycleDelivery(
        workspace_id=delivery.workspace_id,
        operation_id=delivery.operation_id,
        result_status=WorkspaceLifecycleResultStatus.PENDING,
        pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
        continuation=None,
        continuation_claimed=False,
    )
    with pytest.raises(ValueError, match="Exit Wait delivery"):
        replace(
            admitted.workspace_state,
            operations=(
                replace(
                    admitted.workspace_state.operations[0],
                    phase=WorkspaceOperationPhase.WAITING_FOR_TASK,
                    cancellable=False,
                ),
            ),
            exit_delivery=impossible_wait,
        )


def test_existing_save_as_terminal_during_exit_save_keeps_path_and_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a, _b = workspace.observe().tabs
    target = (tmp_path / "existing-a-save-as.movix").resolve()
    existing_entered = Event()
    release_existing = Event()
    exit_publish_entered = Event()
    release_exit_publish = Event()
    prepare_calls = 0
    publish_calls = 0
    real_prepare = storage.prepare_publication
    real_publish = storage.publish_prepared

    def staged_prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        if prepare_calls == 1:
            existing_entered.set()
            assert release_existing.wait(timeout=5)
        return real_prepare(request)

    def staged_publish(plan):
        nonlocal publish_calls
        publish_calls += 1
        if publish_calls == 1:
            exit_publish_entered.set()
            assert release_exit_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "prepare_publication", staged_prepare)
    monkeypatch.setattr(storage, "publish_prepared", staged_publish)
    request = SaveWorkspaceProjectAsRequest(
        tab_id=a.tab_id,
        session_id=a.session_id,
        target=target,
        replace_existing=False,
        expected_tab_revision=a.tab_revision,
        expected_session_revision=a.session_revision,
        expected_project_revision=a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        existing_future = pool.submit(workspace.save_project_as, request)
        assert existing_entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b_exit = admitted.decision.tabs[1]
        plan_future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            ),
        )
        assert exit_publish_entered.wait(timeout=5)
        execution = workspace.observe().exit_delivery.continuation
        release_existing.set()
        saved_as = existing_future.result(timeout=5)
        assert saved_as.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert saved_as.operation_id == admitted.decision.tabs[0].lifecycle_dependency.owner_operation_id
        a_state = next(tab for tab in saved_as.workspace_state.tabs if tab.tab_id == a.tab_id)
        assert a_state.path == target
        assert not a_state.is_dirty
        assert saved_as.workspace_state.exit_delivery.continuation == execution
        assert saved_as.workspace_state.tabs[1].status is ProjectTabStatus.SAVING
        release_exit_publish.set()
        completed = plan_future.result(timeout=5)

    _assert_exit_acceptance_and_observe_closed(workspace, completed)
    assert storage.read_file(target)


def test_existing_save_failure_during_exit_save_defers_replacement_to_child_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    a, _b = workspace.observe().tabs
    existing_entered = Event()
    release_existing = Event()
    exit_publish_entered = Event()
    release_exit_publish = Event()
    prepare_calls = 0
    publish_calls = 0
    real_prepare = storage.prepare_publication
    real_publish = storage.publish_prepared

    def staged_prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        if prepare_calls == 1:
            existing_entered.set()
            assert release_existing.wait(timeout=5)
        return real_prepare(request)

    def staged_publish(plan):
        nonlocal publish_calls
        publish_calls += 1
        if publish_calls == 1:
            exit_publish_entered.set()
            assert release_exit_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "prepare_publication", staged_prepare)
    monkeypatch.setattr(storage, "publish_prepared", staged_publish)
    request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        existing_future = pool.submit(workspace.save_project, request)
        assert existing_entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b_exit = admitted.decision.tabs[1]
        plan_future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            ),
        )
        assert exit_publish_entered.wait(timeout=5)
        publishing = workspace.observe()
        execution = publishing.exit_delivery.continuation
        release_existing.set()
        failed = existing_future.result(timeout=5)
        assert failed.status is WorkspaceLifecycleResultStatus.REJECTED
        assert failed.error is not None
        assert failed.workspace_state.workspace_revision == publishing.workspace_revision + 1
        assert failed.workspace_state.exit_delivery.continuation == execution
        assert failed.workspace_state.exit_delivery.decision is None
        assert failed.workspace_state.tabs[1].status is ProjectTabStatus.SAVING
        release_exit_publish.set()
        replacement = plan_future.result(timeout=5)

    assert replacement.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    assert replacement.workspace_state.workspace_revision == (
        failed.workspace_state.workspace_revision + 1
    )
    assert next(tab for tab in replacement.decision.tabs if tab.tab_id == a.tab_id).is_dirty
    assert replacement.error is None


def test_claimed_return_survives_existing_terminal_until_exit_save_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a, _b = workspace.observe().tabs
    existing_entered = Event()
    release_existing = Event()
    exit_publish_entered = Event()
    release_exit_publish = Event()
    prepare_calls = 0
    publish_calls = 0
    real_prepare = storage.prepare_publication
    real_publish = storage.publish_prepared

    def staged_prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        if prepare_calls == 1:
            existing_entered.set()
            assert release_existing.wait(timeout=5)
        return real_prepare(request)

    def staged_publish(plan):
        nonlocal publish_calls
        publish_calls += 1
        if publish_calls == 1:
            exit_publish_entered.set()
            assert release_exit_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "prepare_publication", staged_prepare)
    monkeypatch.setattr(storage, "publish_prepared", staged_publish)
    request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        existing_future = pool.submit(workspace.save_project, request)
        assert existing_entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b_exit = admitted.decision.tabs[1]
        plan_future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            ),
        )
        assert exit_publish_entered.wait(timeout=5)
        publishing = workspace.observe()
        returned = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                publishing.exit_delivery.continuation,
                cancel=True,
            )
        )
        assert returned.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        release_existing.set()
        existing = existing_future.result(timeout=5)
        assert existing.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert existing.workspace_state.exit_delivery.continuation is None
        assert existing.workspace_state.exit_delivery.continuation_claimed
        assert existing.workspace_state.tabs[1].status is ProjectTabStatus.SAVING
        release_exit_publish.set()
        cancelled = plan_future.result(timeout=5)

    assert cancelled.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert cancelled.workspace_state.status is workspace_module.WorkspaceStatus.ACTIVE
    assert tuple(tab.is_dirty for tab in cancelled.workspace_state.tabs) == (
        False,
        False,
    )


def test_existing_quarantine_consumes_delivery_but_exit_save_finishes_exact_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    storage.queue_outcome(
        _ProjectPublicationDisposition.OUTCOME_UNKNOWN,
        publish_on_unknown=True,
    )
    a, b = workspace.observe().tabs
    existing_entered = Event()
    release_existing = Event()
    exit_publish_entered = Event()
    release_exit_publish = Event()
    prepare_calls = 0
    publish_calls = 0
    real_prepare = storage.prepare_publication
    real_publish = storage.publish_prepared

    def staged_prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        if prepare_calls == 1:
            existing_entered.set()
            assert release_existing.wait(timeout=5)
        return real_prepare(request)

    def staged_publish(plan):
        nonlocal publish_calls
        publish_calls += 1
        if publish_calls == 1:
            exit_publish_entered.set()
            assert release_exit_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "prepare_publication", staged_prepare)
    monkeypatch.setattr(storage, "publish_prepared", staged_publish)
    request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        existing_future = pool.submit(workspace.save_project, request)
        assert existing_entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b_exit = admitted.decision.tabs[1]
        plan_future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            ),
        )
        assert exit_publish_entered.wait(timeout=5)
        execution = workspace.observe().exit_delivery.continuation
        release_existing.set()
        with pytest.raises(WorkspaceInvariantError):
            existing_future.result(timeout=5)
        quarantined = workspace.observe()
        assert quarantined.exit_delivery is None
        assert quarantined.tabs[1].status is ProjectTabStatus.SAVING
        release_exit_publish.set()
        with pytest.raises(WorkspaceInvariantError):
            plan_future.result(timeout=5)

    b_session = workspace.get_project_session(tab_id=b.tab_id, session_id=b.session_id)
    assert b_session.observe().state.status is ProjectSessionStatus.READY
    assert not b_session.observe().state.is_dirty
    after = workspace.observe()
    assert after.exit_delivery is None
    revision = after.workspace_revision
    for token in (admitted.continuation, execution):
        replay = workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(token, cancel=True)
        )
        assert replay.status is WorkspaceLifecycleResultStatus.REJECTED
        assert replay.workspace_state.workspace_revision == revision


def test_exit_save_clone_storage_and_result_materialization_stay_outside_workspace_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(
        tmp_path,
        names=("A", "B"),
    )
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    session = workspace._tabs[0].session
    session_type = type(session)

    def assert_unlocked(callable_):
        def checked(*args, **kwargs):
            assert not workspace._lock._is_owned()
            return callable_(*args, **kwargs)

        return checked

    monkeypatch.setattr(
        project_session_module,
        "clone_target_project",
        assert_unlocked(project_session_module.clone_target_project),
    )
    monkeypatch.setattr(
        project_session_module,
        "create_project_semantic_snapshot",
        assert_unlocked(project_session_module.create_project_semantic_snapshot),
    )
    monkeypatch.setattr(
        storage,
        "prepare_publication",
        assert_unlocked(storage.prepare_publication),
    )
    monkeypatch.setattr(
        storage,
        "publish_prepared",
        assert_unlocked(storage.publish_prepared),
    )
    monkeypatch.setattr(
        session_type,
        "_resolve_save_completion",
        assert_unlocked(session_type._resolve_save_completion),
    )
    dirty = next(tab for tab in admitted.decision.tabs if tab.is_dirty)
    result = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(
                admitted.decision,
                {dirty.tab_id: ExitTabDecision.SAVE},
            ),
        )
    )

    assert result.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED


def test_existing_terminal_before_exit_save_admission_replaces_without_admitting_child(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a, b = workspace.observe().tabs
    b_session = workspace.get_project_session(tab_id=b.tab_id, session_id=b.session_id)
    existing_entered = Event()
    release_existing = Event()
    child_freeze_entered = Event()
    release_child_freeze = Event()
    prepare_calls = 0
    real_prepare = storage.prepare_publication
    session_type = type(b_session)
    real_freeze = session_type._freeze_save_candidate

    def staged_prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        if prepare_calls == 1:
            existing_entered.set()
            assert release_existing.wait(timeout=5)
        return real_prepare(request)

    def blocking_child_freeze(exact_session, *args, **kwargs):
        if exact_session is b_session:
            child_freeze_entered.set()
            assert release_child_freeze.wait(timeout=5)
        return real_freeze(exact_session, *args, **kwargs)

    monkeypatch.setattr(storage, "prepare_publication", staged_prepare)
    monkeypatch.setattr(session_type, "_freeze_save_candidate", blocking_child_freeze)
    request = SaveWorkspaceProjectRequest(
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.project_revision,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        existing_future = pool.submit(workspace.save_project, request)
        assert existing_entered.wait(timeout=5)
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b_exit = admitted.decision.tabs[1]
        plan_future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            ),
        )
        assert child_freeze_entered.wait(timeout=5)
        release_existing.set()
        existing = existing_future.result(timeout=5)
        assert existing.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert existing.workspace_state.exit_delivery.pending_kind is (
            WorkspaceLifecyclePendingKind.DECISION_REQUIRED
        )
        release_child_freeze.set()
        replacement = plan_future.result(timeout=5)

    assert replacement.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    assert replacement.workspace_state == existing.workspace_state
    b_state = next(tab for tab in replacement.workspace_state.tabs if tab.tab_id == b.tab_id)
    assert b_state.status is ProjectTabStatus.READY
    assert b_state.is_dirty
    assert prepare_calls == 1


@pytest.mark.parametrize(
    "mismatch",
    ("operation", "target", "replace", "snapshot", "identity"),
)
def test_exit_save_rejects_mismatched_prepublication_plan_before_publish(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mismatch: str,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(
        tmp_path,
        names=("A", "B"),
    )
    first_dirty = next(tab for tab in admitted.decision.tabs if tab.is_dirty)
    reliable_before = storage.read_file(first_dirty.path)
    publish_calls = 0
    real_prepare = storage.prepare_publication

    def mismatched_prepare(request):
        plan = real_prepare(request)
        if mismatch == "operation":
            object.__setattr__(plan, "operation_id", "forged-operation")
        elif mismatch == "target":
            object.__setattr__(
                plan,
                "target",
                (tmp_path / "forged-target.movix").resolve(),
            )
        elif mismatch == "replace":
            object.__setattr__(plan, "replace_existing", False)
        elif mismatch == "snapshot":
            object.__setattr__(plan, "snapshot_sha256", "1" * 64)
        else:
            object.__setattr__(
                plan,
                "expected_target_identity",
                replace(
                    plan.expected_target_identity,
                    location_key="forged-location",
                ),
            )
        return plan

    def unexpected_publish(plan):
        nonlocal publish_calls
        publish_calls += 1
        raise AssertionError("mismatched Exit Save plan must not publish")

    monkeypatch.setattr(storage, "prepare_publication", mismatched_prepare)
    monkeypatch.setattr(storage, "publish_prepared", unexpected_publish)
    result = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            admitted.continuation,
            exit_plan=_exit_plan(
                admitted.decision,
                {first_dirty.tab_id: ExitTabDecision.SAVE},
            ),
        )
    )

    assert publish_calls == 0
    assert result.status is WorkspaceLifecycleResultStatus.PENDING
    assert result.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
    assert result.error.code is ProjectSessionErrorCode.PUBLICATION_PLAN_MISMATCH
    assert result.project_session_result.error == result.error
    assert storage.read_file(first_dirty.path) == reliable_before
    assert storage.remaining_temporaries == ()
    failed_tab = next(
        tab for tab in result.workspace_state.tabs if tab.tab_id == first_dirty.tab_id
    )
    assert failed_tab.is_dirty
    assert failed_tab.status is ProjectTabStatus.READY


@pytest.mark.parametrize(
    "mismatch",
    (
        "outcome_plan",
        "receipt_operation",
        "receipt_target",
        "receipt_snapshot",
        "receipt_replace",
        "receipt_bytes",
        "plan_after_publish",
        "identity_path",
        "identity_location",
        "identity_volume",
        "identity_existence",
        "identity_file_kind",
    ),
)
def test_exit_save_quarantines_every_published_correlation_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mismatch: str,
) -> None:
    workspace, storage, _before, admitted = _admit_dirty_exit(
        tmp_path,
        names=("A", "B"),
    )
    first_dirty = next(tab for tab in admitted.decision.tabs if tab.is_dirty)
    real_publish = storage.publish_prepared
    real_discard = storage.discard_prepared
    discard_calls = 0
    execution_tokens = []

    def mismatched_publish(plan):
        execution_tokens.append(workspace.observe().exit_delivery.continuation)
        outcome = real_publish(plan)
        if mismatch == "outcome_plan":
            return replace(outcome, plan_id="forged-plan")
        if mismatch.startswith("receipt_"):
            receipt = outcome.receipt
            if mismatch == "receipt_operation":
                receipt = replace(receipt, operation_id="forged-operation")
            elif mismatch == "receipt_target":
                receipt = replace(
                    receipt,
                    target=(tmp_path / "forged-receipt.movix").resolve(),
                )
            elif mismatch == "receipt_snapshot":
                receipt = replace(receipt, published_sha256="2" * 64)
            elif mismatch == "receipt_replace":
                receipt = replace(receipt, replace_existing=False)
            else:
                receipt = replace(receipt, byte_count=receipt.byte_count + 1)
            return replace(outcome, receipt=receipt)
        if mismatch == "plan_after_publish":
            object.__setattr__(plan, "snapshot_sha256", "3" * 64)
            return outcome
        identity = outcome.actual_target_identity
        if mismatch == "identity_path":
            forged = (tmp_path / "forged-identity.movix").resolve()
            identity = replace(
                identity,
                requested_path=forged,
                publication_path=forged,
            )
        elif mismatch == "identity_location":
            identity = replace(identity, location_key="forged-location")
        elif mismatch == "identity_volume":
            identity = replace(identity, volume_key="forged-volume")
        elif mismatch == "identity_existence":
            identity = replace(
                identity,
                object_key=None,
                exists=False,
                is_regular_file=False,
            )
        else:
            identity = replace(identity, is_regular_file=False)
        return replace(outcome, actual_target_identity=identity)

    def record_discard(plan):
        nonlocal discard_calls
        discard_calls += 1
        return real_discard(plan)

    monkeypatch.setattr(storage, "publish_prepared", mismatched_publish)
    monkeypatch.setattr(storage, "discard_prepared", record_discard)
    with pytest.raises(WorkspaceInvariantError):
        workspace.continue_lifecycle(
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {first_dirty.tab_id: ExitTabDecision.SAVE},
                ),
            )
        )

    quarantined = workspace.observe()
    assert discard_calls == 0
    assert quarantined.status is workspace_module.WorkspaceStatus.EXIT_PREPARING
    assert quarantined.exit_delivery is None
    assert next(
        tab for tab in quarantined.tabs if tab.tab_id == first_dirty.tab_id
    ).status is ProjectTabStatus.SAVING
    revision = quarantined.workspace_revision
    stale = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(execution_tokens[0], cancel=True)
    )
    assert stale.status is WorkspaceLifecycleResultStatus.REJECTED
    assert stale.error.code is WorkspaceOperationErrorCode.OPERATION_STALE
    assert stale.workspace_state.workspace_revision == revision


@pytest.mark.parametrize(
    "existing_terminal",
    (
        "save_success",
        "save_as_success",
        "save_failure",
        "save_as_failure",
        "close_cancel",
        "close_success",
    ),
)
def test_existing_terminal_result_keeps_exact_preceding_workspace_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    existing_terminal: str,
) -> None:
    workspace, storage = _workspace_with_two_dirty_tabs(tmp_path)
    a, b = workspace.observe().tabs
    existing_prepare_entered = Event()
    release_existing_prepare = Event()
    exit_publish_entered = Event()
    release_exit_publish = Event()
    materialization_entered = Event()
    release_materialization = Event()
    captured_states = []
    a_operation_ids = []
    real_prepare = storage.prepare_publication
    real_publish = storage.publish_prepared

    save_as = "save_as" in existing_terminal
    save_terminal = existing_terminal.startswith("save")
    should_fail = existing_terminal.endswith("failure")
    save_as_target = (tmp_path / "barrier-save-as.movix").resolve()
    a_publication_target = save_as_target if save_as else a.path

    def staged_prepare(request):
        if save_terminal and request.target == a_publication_target:
            existing_prepare_entered.set()
            assert release_existing_prepare.wait(timeout=5)
        return real_prepare(request)

    def staged_publish(plan):
        if plan.target == b.path:
            exit_publish_entered.set()
            assert release_exit_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "prepare_publication", staged_prepare)
    monkeypatch.setattr(storage, "publish_prepared", staged_publish)
    if should_fail:
        storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)

    if save_terminal:
        real_resolve = project_session_module.ProjectSession._resolve_save_completion

        def blocking_resolve(session, completion):
            if completion.operation_id in a_operation_ids:
                captured_states.append(workspace.observe())
                materialization_entered.set()
                assert release_materialization.wait(timeout=5)
            return real_resolve(session, completion)

        monkeypatch.setattr(
            project_session_module.ProjectSession,
            "_resolve_save_completion",
            blocking_resolve,
        )
        request = (
            SaveWorkspaceProjectAsRequest(
                tab_id=a.tab_id,
                session_id=a.session_id,
                target=save_as_target,
                replace_existing=False,
                expected_tab_revision=a.tab_revision,
                expected_session_revision=a.session_revision,
                expected_project_revision=a.project_revision,
            )
            if save_as
            else SaveWorkspaceProjectRequest(
                a.tab_id,
                a.session_id,
                a.tab_revision,
                a.session_revision,
                a.project_revision,
            )
        )
        start_existing = workspace.save_project_as if save_as else workspace.save_project
        close = None
    else:
        close = request_close_tab(workspace, a.tab_id)
        real_result_from_state = workspace._result_from_state

        def blocking_result_from_state(status, operation_id, workspace_state, **kwargs):
            if operation_id == close.operation_id:
                captured_states.append(workspace_state)
                materialization_entered.set()
                assert release_materialization.wait(timeout=5)
            return real_result_from_state(
                status,
                operation_id,
                workspace_state,
                **kwargs,
            )

        monkeypatch.setattr(
            workspace,
            "_result_from_state",
            blocking_result_from_state,
        )
        request = ContinueWorkspaceLifecycleRequest(
            close.continuation,
            dirty_decision=(
                ExitTabDecision.DISCARD
                if existing_terminal == "close_success"
                else None
            ),
            cancel=existing_terminal == "close_cancel",
        )
        start_existing = workspace.continue_lifecycle

    with ThreadPoolExecutor(max_workers=3) as pool:
        if save_terminal:
            existing_future = pool.submit(start_existing, request)
            assert existing_prepare_entered.wait(timeout=5)
            a_operation_ids.append(workspace.observe().tabs[0].operation_id)
        else:
            existing_future = None
        admitted = workspace.exit_workspace(
            ExitWorkspaceRequest(workspace.observe().workspace_revision)
        )
        b_exit = next(tab for tab in admitted.decision.tabs if tab.tab_id == b.tab_id)
        plan_future = pool.submit(
            workspace.continue_lifecycle,
            ContinueWorkspaceLifecycleRequest(
                admitted.continuation,
                exit_plan=_exit_plan(
                    admitted.decision,
                    {b_exit.tab_id: ExitTabDecision.SAVE},
                ),
            ),
        )
        assert exit_publish_entered.wait(timeout=5)
        if save_terminal:
            release_existing_prepare.set()
        else:
            existing_future = pool.submit(start_existing, request)
        assert materialization_entered.wait(timeout=5)
        exact_a_state = captured_states[0]
        b_during_a = next(tab for tab in exact_a_state.tabs if tab.tab_id == b.tab_id)
        assert b_during_a.status is ProjectTabStatus.SAVING
        assert exact_a_state.operations[-1].phase is WorkspaceOperationPhase.PUBLISHING

        release_exit_publish.set()
        plan_result = plan_future.result(timeout=5)
        after_b = workspace.observe()
        assert after_b.workspace_revision > exact_a_state.workspace_revision
        assert after_b != exact_a_state
        release_materialization.set()
        assert existing_future is not None
        existing = existing_future.result(timeout=5)

    assert existing.workspace_state == exact_a_state
    if existing_terminal in {"save_failure", "save_as_failure"}:
        assert existing.status is WorkspaceLifecycleResultStatus.REJECTED
        assert existing.error is not None
        assert plan_result.pending_kind is (
            WorkspaceLifecyclePendingKind.DECISION_REQUIRED
        )
    elif existing_terminal == "close_cancel":
        assert existing.status is WorkspaceLifecycleResultStatus.CANCELLED
        assert any(tab.tab_id == a.tab_id for tab in existing.workspace_state.tabs)
        assert plan_result.pending_kind is (
            WorkspaceLifecyclePendingKind.DECISION_REQUIRED
        )
    else:
        assert existing.status is WorkspaceLifecycleResultStatus.COMMITTED
        if existing_terminal == "close_success":
            assert all(tab.tab_id != a.tab_id for tab in existing.workspace_state.tabs)
        assert after_b.status is workspace_module.WorkspaceStatus.CLOSED


def test_exit_child_prepare_accept_and_terminal_boundaries_are_observable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    for name in ("A", "B"):
        assert new_project(
            workspace,
            (tmp_path / f"child-boundary-{name.lower()}.movix").resolve(),
            name,
        ).status is WorkspaceLifecycleResultStatus.COMMITTED
    before = workspace.observe()
    original_ids = tuple(tab.tab_id for tab in before.tabs)
    internal_tabs = tuple(workspace._tabs)
    initial_tab_revisions = tuple(tab.tab_revision for tab in internal_tabs)
    initial_session_revisions = tuple(tab.session_revision for tab in before.tabs)
    gate = Barrier(2)
    real_prepare = workspace._prepare_exit_child
    real_accept = workspace._accept_exit_child
    real_terminal = workspace._terminal_exit_child

    def stop_after(method):
        def wrapped(*args, **kwargs):
            result = method(*args, **kwargs)
            gate.wait(timeout=5)
            gate.wait(timeout=5)
            return result

        return wrapped

    monkeypatch.setattr(workspace, "_prepare_exit_child", stop_after(real_prepare))
    monkeypatch.setattr(workspace, "_accept_exit_child", stop_after(real_accept))
    monkeypatch.setattr(workspace, "_terminal_exit_child", stop_after(real_terminal))
    expected_statuses = (
        (ProjectTabStatus.CLOSE_PREPARING, ProjectTabStatus.READY),
        (ProjectTabStatus.CLOSING, ProjectTabStatus.READY),
        (ProjectTabStatus.CLOSING, ProjectTabStatus.READY),
        (ProjectTabStatus.CLOSING, ProjectTabStatus.CLOSE_PREPARING),
        (ProjectTabStatus.CLOSING, ProjectTabStatus.CLOSING),
        (ProjectTabStatus.CLOSING, ProjectTabStatus.CLOSING),
    )
    expected_tab_revision_offsets = (
        (1, 0),
        (2, 0),
        (2, 0),
        (2, 1),
        (2, 2),
        (2, 2),
    )
    expected_session_revision_offsets = (
        (1, 0),
        (2, 0),
        (3, 0),
        (3, 1),
        (3, 2),
        (3, 3),
    )
    observed_revisions = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            workspace.exit_workspace,
            ExitWorkspaceRequest(before.workspace_revision),
        )
        for statuses, tab_offsets, session_offsets in zip(
            expected_statuses,
            expected_tab_revision_offsets,
            expected_session_revision_offsets,
            strict=True,
        ):
            gate.wait(timeout=5)
            state = workspace.observe()
            observed_revisions.append(state.workspace_revision)
            assert state.status is workspace_module.WorkspaceStatus.EXITING
            assert tuple(tab.tab_id for tab in state.tabs) == original_ids
            assert tuple(tab.status for tab in state.tabs) == statuses
            assert tuple(tab.tab_revision for tab in state.tabs) == tuple(
                revision + offset
                for revision, offset in zip(
                    initial_tab_revisions,
                    tab_offsets,
                    strict=True,
                )
            )
            assert tuple(tab.session_revision for tab in state.tabs) == tuple(
                revision + offset
                for revision, offset in zip(
                    initial_session_revisions,
                    session_offsets,
                    strict=True,
                )
            )
            assert state.exit_delivery.pending_kind is (
                WorkspaceLifecyclePendingKind.CHILD_TERMINAL
            )
            assert state.operations[0].phase is WorkspaceOperationPhase.TEARING_DOWN
            assert not state.operations[0].cancellable
            gate.wait(timeout=5)
        accepted = future.result(timeout=5)

    assert observed_revisions == list(
        range(before.workspace_revision + 2, before.workspace_revision + 8)
    )
    assert accepted.status is WorkspaceLifecycleResultStatus.PENDING
    assert accepted.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    assert accepted.workspace_state.workspace_revision == before.workspace_revision + 1
    assert tuple(tab.tab_id for tab in accepted.workspace_state.tabs) == original_ids
    closed = workspace.observe()
    assert closed.status is workspace_module.WorkspaceStatus.CLOSED
    assert closed.tabs == ()
    assert closed.workspace_revision == before.workspace_revision + 8
    assert tuple(tab.tab_revision for tab in internal_tabs) == tuple(
        revision + 3 for revision in initial_tab_revisions
    )
