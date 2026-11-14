from __future__ import annotations

import copy
import inspect
import json
from fractions import Fraction
from pathlib import Path
from threading import Event, Thread

import pytest

import movix.app as app
import movix.app.magnetic as magnetic_module
import movix.app.workspace_commands as command_module
from movix.app import (
    CommandDialogCancelledPayload,
    CommandId,
    CommandOwnerError,
    CommandReasonCode,
    CommandResultStatus,
    CommandShellEffectKind,
    CloseProjectTabRequest,
    CloseTaskAction,
    CloseTaskDecision,
    ContinueWorkspaceLifecycleRequest,
    ExitWorkspaceRequest,
    ExportCommandObservation,
    ExportStartCommandPayload,
    MediaImportConfirmation,
    ExitTaskAction,
    ExitTaskKind,
    ExitTaskObservation,
    ExitTaskPhase,
    ExitTaskPlanItem,
    ExitTabDecision,
    ExitWorkspacePlan,
    FocusScope,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    PreviewCommandObservation,
    AddTrackCommandPayload,
    RemoveTrackCommandPayload,
    RenameTrackCommandPayload,
    ReorderTrackCommandPayload,
    SetClipMuteCommandPayload,
    SetClipBlendModeCommandPayload,
    SetClipMirrorCommandPayload,
    SetClipSpeedCommandPayload,
    CreateFreezeFrameCommandPayload,
    SetClipOpacityCommandPayload,
    SetClipTransformCommandPayload,
    SetTrackLockCommandPayload,
    SetTrackMuteCommandPayload,
    SetTrackSoloCommandPayload,
    SetTrackSyncLockCommandPayload,
    SelectionSummary,
    SaveWorkspaceProjectRequest,
    SwitchCurrentTabRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandOrigin,
    WorkspaceCommandPending,
    WorkspaceCommandPendingKind,
    WorkspaceCommandResult,
    WorkspaceCommandRouter,
    WorkspaceCommandScope,
    WorkspaceCommandTarget,
    WorkspaceContinuationRejectionCode,
    WorkspaceLifecyclePendingKind,
    WorkspaceLifecycleResultStatus,
)
from movix.core import (
    ClipBlendMode,
    ClipTransform,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    ProjectFormatError,
    ProjectFormatErrorCode,
    TrackKind,
)
from movix.core._project_codec import project_to_bytes
from movix.editing import (
    ProjectEditRequest,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectMutationOrigin,
)
from movix.editing._edits import (
    ReplaceProgramSettingsEdit as ReplaceProgramSettingsEdit,
)
from movix.compiler import compile_simple_plan
from movix.core import LocalFileObservation, LocalFileType, Time
from movix.export import observe_local_file


def _export_payload(path: Path) -> ExportStartCommandPayload:
    """Build the exact-start payload for one still-missing target."""
    return ExportStartCommandPayload(observe_local_file(path))
from movix.app.workspace import (
    WorkspaceLifecycleResult,
    WorkspaceOperationError,
    WorkspaceOperationErrorCode,
    WorkspaceOperationPhase,
)
from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.app.workspace_timeline_drag import _WorkspaceTimelineDragOwner
from tests.compiler.test_simple_plan import make_plan
from tests.core.support import project_document_context


COMMAND_PUBLIC_API = (
    "CommandId",
    "CommandReasonCode",
    "FocusScope",
    "SelectionSummary",
    "CommandInteractionContext",
    "PreviewCommandObservation",
    "ExportCommandObservation",
    "CommandState",
    "CommandStateSnapshot",
    "WorkspaceCommandStateSnapshot",
    "CommandResultStatus",
    "CommandDialogKind",
    "CommandShellEffectKind",
    "ExportStartCommandPayload",
    "MediaImportConfirmation",
    "MediaRelinkConfirmation",
    "MediaRemoveAssetConfirmation",
    "MediaCreateBinCommandPayload",
    "MediaDeleteBinCommandPayload",
    "MediaMoveAssetsCommandPayload",
    "MediaRenameBinCommandPayload",
    "MediaSetAssetMetadataCommandPayload",
    "MediaReplaceConfirmation",
    "MediaStreamReselectConfirmation",
    "AddTimelineTransitionCommandPayload",
    "DeleteTimelineTransitionCommandPayload",
    "UpdateTimelineTransitionCommandPayload",
    "AddTrackCommandPayload",
    "AppendCommandPayload",
    "InsertCommandPayload",
    "OverwriteCommandPayload",
    "PlaceCommandPayload",
    "place_payload_from_drop_plan",
    "RemoveTrackCommandPayload",
    "RenameTrackCommandPayload",
    "ReorderTrackCommandPayload",
    "DetachClipCommandPayload",
    "PasteClipsCommandPayload",
    "SetClipMuteCommandPayload",
    "AddClipEffectCommandPayload",
    "SetClipEffectParamsCommandPayload",
    "SetClipEffectRangeCommandPayload",
    "SetClipEffectEnabledCommandPayload",
    "MoveClipEffectCommandPayload",
    "SetClipEffectMaskCommandPayload",
    "RemoveClipEffectMaskCommandPayload",
    "ResetClipEffectMaskCommandPayload",
    "ResetClipEffectCommandPayload",
    "RemoveClipEffectCommandPayload",
    "SetClipAudioFadeCommandPayload",
    "SetClipBlendModeCommandPayload",
    "SetClipMirrorCommandPayload",
    "SetClipSpeedCommandPayload",
    "CreateFreezeFrameCommandPayload",
    "SetClipOpacityCommandPayload",
    "SetClipsTransformCommandPayload",
    "SetAudioElementEffectsCommandPayload",
    "SetAudioMixCommandPayload",
    "SetProgramAudioLimiterCommandPayload",
    "SetClipTransformCommandPayload",
    "SetMainMediaTrackCommandPayload",
    "SetTrackLockCommandPayload",
    "SetTrackMuteCommandPayload",
    "SetTrackSoloCommandPayload",
    "SetTrackSyncLockCommandPayload",
    "CommandDialogCancelledPayload",
    "CommandOwnerError",
    "CommandDialogRequest",
    "CommandShellEffect",
    "WorkspaceCommandPendingKind",
    "WorkspaceCommandPending",
    "WorkspaceCommandScope",
    "WorkspaceCommandTarget",
    "WorkspaceCommandInvocation",
    "WorkspaceCommandOrigin",
    "WorkspaceCommandContinuation",
    "WorkspaceCommandResult",
    "WorkspaceCommandRejectionCode",
    "WorkspaceCommandRejection",
    "WorkspaceContinuationRejectionCode",
    "WorkspaceContinuationRejection",
    "WorkspaceCommandRouter",
)


_COMMAND_OWNER_CLOSED_SET = (
    "workspace",
    "project_session",
    "project_format",
    "project_storage",
    "editing",
    "preview",
    "export",
    "shell_effect",
)
_PROJECT_FORMAT_SAFE_MESSAGES = {
    ProjectFormatErrorCode.INVALID_JSON: "The project file is invalid.",
    ProjectFormatErrorCode.UNSUPPORTED_SCHEMA: (
        "The project file uses an unsupported schema."
    ),
    ProjectFormatErrorCode.MISSING_FIELD: "The project file format is invalid.",
    ProjectFormatErrorCode.UNKNOWN_FIELD: "The project file format is invalid.",
    ProjectFormatErrorCode.INVALID_FIELD: "The project file format is invalid.",
    ProjectFormatErrorCode.REFERENCE_ERROR: (
        "The project file references unavailable data."
    ),
    ProjectFormatErrorCode.MODEL_INVALID: (
        "The project file contains invalid project data."
    ),
}


def _settings(width: int = 1_920) -> ProgramSettings:
    return ProgramSettings(
        FrameRate(25, 1),
        ProgramCanvas(width, 1_080, Fraction(1, 1)),
    )


def _create(router: WorkspaceCommandRouter, target: Path, name: str):
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"{name}-dialog",
            CommandId.DOCUMENT_NEW,
            before.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    return router.continue_pending(
        continuation=initial.continuation,
        payload=NewWorkspaceProjectRequest(
            name,
            f"{name} Sequence",
            f"{name} Timeline",
            target.resolve(),
            False,
            _settings(),
            initial.origin.captured_workspace_revision,
        ),
    )


def _target(snapshot) -> WorkspaceCommandTarget:
    return WorkspaceCommandTarget(
        snapshot.tab_id,
        snapshot.session_id,
        snapshot.runtime_id,
        snapshot.runtime_generation,
        snapshot.tab_revision,
        snapshot.session_revision,
        snapshot.project_revision,
        snapshot.runtime_revision,
        snapshot.command_revision,
        snapshot.focus_scope,
        snapshot.focus_epoch,
        snapshot.selection_correlation,
    )


def _open_compiled(router: WorkspaceCommandRouter, target: Path) -> None:
    context = project_document_context(target)
    project = compile_simple_plan(
        make_plan(),
        sequence_id="sequence-main",
        sequence_name="Program",
        program_settings=_settings(),
        project_document_context=context,
    )
    target.write_bytes(project_to_bytes(project, target_context=context))
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"open-compiled-dialog-{target.stem}",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    result = router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            target.resolve(), initial.origin.captured_workspace_revision
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED


def _open_two_video_tracks(
    router: WorkspaceCommandRouter,
    target: Path,
) -> None:
    plan = copy.deepcopy(make_plan())
    plan["timeline"]["tracks"].append(
        {"id": "track-v2", "name": "V2", "kind": "video"}
    )
    context = project_document_context(target)
    project = compile_simple_plan(
        plan,
        sequence_id="sequence-main",
        sequence_name="Program",
        program_settings=_settings(),
        project_document_context=context,
    )
    target.write_bytes(
        project_to_bytes(project, target_context=context)
    )
    _open_existing(router, target)


def _open_existing(router: WorkspaceCommandRouter, target: Path) -> None:
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"open-existing-dialog-{target.stem}",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    result = router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            target.resolve(),
            initial.origin.captured_workspace_revision,
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED


def _compiled_v05_bytes(target: Path) -> bytes:
    context = project_document_context(target)
    project = compile_simple_plan(
        make_plan(),
        sequence_id="sequence-main",
        sequence_name="Program",
        program_settings=_settings(),
        project_document_context=context,
    )
    return project_to_bytes(project, target_context=context)


def _project_format_open_content(target: Path, case_name: str) -> str:
    schemas = {
        "legacy_v0.1": "movix.project.v0.1",
        "legacy_v0.2": "movix.project.v0.2",
        "legacy_v0.3": "movix.project.v0.3",
        "legacy_v0.4": "movix.project.v0.4",
    }
    if case_name in schemas:
        return json.dumps({"schema": schemas[case_name]})
    if case_name == "invalid_json":
        return "not-json {"
    if case_name == "missing_schema":
        return json.dumps({"id": "missing-schema"})
    if case_name == "schema_type":
        return json.dumps({"schema": 42})

    document = json.loads(_compiled_v05_bytes(target))
    if case_name == "unknown_field":
        document["unexpected"] = True
    elif case_name == "reference_error":
        document["sequence"]["timeline_id"] = "missing-timeline"
    elif case_name == "model_invalid":
        items = document["timeline"]["tracks"][0]["items"]
        items.append(copy.deepcopy(items[0]))
    else:
        raise AssertionError(f"unknown project format case: {case_name}")
    return json.dumps(document)


def _begin_timeline_drag(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
    *,
    drag_id: str = "drag-test",
    clip_id: str = "clip-v1-001",
):
    target = router.snapshot().current_target
    assert target is not None
    router.update_interaction(
        target=target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=(clip_id,),
        primary_clip_id=clip_id,
    )
    target = router.snapshot().current_target
    router.update_interaction(
        target=target,
        timeline_drag_active=True,
    )
    target = router.snapshot().current_target
    owner = _WorkspaceTimelineDragOwner(workspace, router)
    binding = owner.begin(target=target, drag_id=drag_id)
    assert binding is not None
    return owner, binding, target


def _history_cursor(workspace: Workspace, target: WorkspaceCommandTarget) -> int:
    return workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe().editing.history.cursor


class _BoundPreviewRuntime:
    def __init__(self, tab, *, error_on_retry: bool = False) -> None:
        self.tab = tab
        self.status = PlaybackStatus.PAUSED
        self.requested_playing = False
        self.video_time = Time.seconds(2)
        self.error_on_retry = error_on_retry
        self.calls: list[CommandId] = []

    def observe_preview(self) -> PreviewCommandObservation:
        return PreviewCommandObservation(
            self.tab.tab_id,
            self.tab.session_id,
            self.tab.runtime_id,
            self.tab.runtime_generation,
            self.status,
            self.requested_playing,
            self.video_time,
        )

    def invoke_preview(self, command_id: CommandId):
        self.calls.append(command_id)
        error = None
        if command_id is CommandId.PLAYBACK_TOGGLE:
            self.requested_playing = not self.requested_playing
            self.status = (
                PlaybackStatus.PLAYING
                if self.requested_playing
                else PlaybackStatus.PAUSED
            )
        elif command_id is CommandId.PLAYBACK_BEGIN:
            self.video_time = Time.zero()
        elif command_id is CommandId.PLAYBACK_RETRY:
            if self.error_on_retry:
                error = PlaybackError(
                    1,
                    0,
                    PlaybackErrorKind.MEDIA,
                    "media_decode_failed",
                    "decode failed",
                )
                self.status = PlaybackStatus.ERROR
            else:
                self.status = PlaybackStatus.PAUSED
        return self.observe_preview(), error


class _BoundExportRuntime:
    def __init__(self, tab, *, fail_on_start: bool = False) -> None:
        self.tab = tab
        self.fail_on_start = fail_on_start
        self.active_job_id = None
        self.cancel_available = False
        self.retry_job_id = None
        self.retry_payload = None
        self.output_path = None
        self.calls: list[object] = []
        self.lease_id = None
        self.lease_job_id = None
        self.cancelled = False
        self.task_observation_id = None
        self.task_actions: list[ExitTaskAction] = []

    def observe_export(self) -> ExportCommandObservation:
        return ExportCommandObservation(
            self.tab.tab_id,
            self.tab.session_id,
            self.tab.runtime_id,
            self.tab.runtime_generation,
            self.active_job_id,
            self.cancel_available,
            self.retry_job_id,
            self.output_path,
        )

    def start_export(self, payload: ExportStartCommandPayload):
        self.calls.append((CommandId.EXPORT_START, payload))
        if self.fail_on_start:
            return (
                self.observe_export(),
                None,
                CommandOwnerError(
                    "export",
                    "preflight_failed",
                    "preflight failed",
                    phase="start",
                ),
            )
        self.active_job_id = f"job-{self.tab.tab_id}"
        self.cancel_available = True
        self.cancelled = False
        return self.observe_export(), self.active_job_id, None

    def enqueue_export(self, payload: ExportStartCommandPayload):
        self.calls.append(("enqueue", payload))
        self.queued_task_id = f"queued-{self.tab.tab_id}"
        return self.observe_export(), self.queued_task_id, None

    def cancel_export(self):
        self.calls.append(CommandId.EXPORT_CANCEL)
        job_id = self.active_job_id
        assert job_id is not None
        self.cancel_available = False
        self.cancelled = True
        return self.observe_export(), job_id, None

    def retry_export(self, payload):
        self.retry_payload = payload
        self.calls.append(CommandId.EXPORT_RETRY)
        self.retry_job_id = None
        self.active_job_id = f"retry-{self.tab.tab_id}"
        self.cancel_available = True
        self.cancelled = False
        return self.observe_export(), self.active_job_id, None

    def commit_export_launch(self, lease_id: str, job_id: str) -> None:
        assert self.active_job_id == job_id
        self.lease_id = lease_id
        self.lease_job_id = job_id
        self.task_observation_id = f"task-{job_id}"

    def observe_exit_task(self):
        if self.active_job_id is None:
            return None
        cancelling = self.cancelled
        allowed = (
            (ExitTaskAction.WAIT,)
            if cancelling
            else (ExitTaskAction.WAIT, ExitTaskAction.CANCEL)
        )
        return ExitTaskObservation(
            self.task_observation_id,
            ExitTaskKind.EXPORT,
            (
                ExitTaskPhase.CANCELLATION_REQUESTED
                if cancelling
                else ExitTaskPhase.RUNNING
            ),
            "Export",
            "Cancelling" if cancelling else "Running",
            allowed,
            tuple((action, action.value) for action in allowed),
        )

    def request_exit_task_action(self, task_observation_id, action):
        task = self.observe_exit_task()
        assert task is not None and task.task_observation_id == task_observation_id
        assert action in task.allowed
        self.task_actions.append(action)
        if action is ExitTaskAction.CANCEL:
            self.cancelled = True
            self.cancel_available = False

    def complete(self, router: WorkspaceCommandRouter) -> bool:
        assert self.lease_id is not None and self.lease_job_id is not None
        lease_id = self.lease_id
        job_id = self.lease_job_id
        self.active_job_id = None
        self.cancel_available = False
        if self.cancelled:
            self.retry_job_id = job_id
            self.output_path = None
        else:
            self.retry_job_id = None
            self.output_path = str((Path.cwd() / f"{job_id}.mp4").resolve())
        released = router._accept_export_runtime_observation(
            self,
            self.observe_export(),
            lease_id=lease_id,
            terminal_job_id=job_id,
        )
        router._workspace._accept_active_task_terminal(self)
        return released


def test_export_runtime_start_uses_exact_continuation_and_one_global_slot(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "export-a.movix").resolve())
    tab_a = workspace.observe().tabs[0]
    runtime_a = _BoundExportRuntime(tab_a)
    router._bind_export_runtime(runtime_a)
    target_a = router.snapshot().current_target
    assert target_a is not None

    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "export-start-a",
            CommandId.EXPORT_START,
            router.snapshot().workspace_revision,
            target=target_a,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    assert initial.dialog_request is not None
    assert initial.continuation is not None
    target_path = (tmp_path / "a.mp4").resolve()
    started = router.continue_pending(
        continuation=initial.continuation,
        payload=_export_payload(target_path),
    )

    assert started.status is CommandResultStatus.PENDING
    assert started.pending == WorkspaceCommandPending(
        WorkspaceCommandPendingKind.EXPORT_JOB,
        job_id=f"job-{tab_a.tab_id}",
    )
    assert workspace.observe().export_slot.tab_id == tab_a.tab_id
    assert workspace.observe().export_slot.job_id == f"job-{tab_a.tab_id}"
    assert runtime_a.calls == [
        (CommandId.EXPORT_START, _export_payload(target_path))
    ]

    _open_compiled(router, (tmp_path / "export-b.movix").resolve())
    tab_b = workspace.observe().tabs[1]
    runtime_b = _BoundExportRuntime(tab_b)
    router._bind_export_runtime(runtime_b)
    # A delivery start while another tab owns the single global slot freezes
    # and queues a new task instead of being rejected.
    queued_start = router.dispatch(
        WorkspaceCommandInvocation(
            "export-start-b",
            CommandId.EXPORT_START,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert queued_start.status is CommandResultStatus.DIALOG_REQUIRED
    assert queued_start.continuation is not None
    target_b_path = (tmp_path / "b.mp4").resolve()
    queued = router.continue_pending(
        continuation=queued_start.continuation,
        payload=_export_payload(target_b_path),
    )
    assert queued.status is CommandResultStatus.EXECUTED
    assert runtime_b.calls == [("enqueue", _export_payload(target_b_path))]
    assert workspace.observe().export_slot.tab_id == tab_a.tab_id
    assert router.snapshot().state_for(CommandId.EXPORT_START).enabled

    assert runtime_a.complete(router)
    assert not runtime_a.complete(router)
    assert workspace.observe().export_slot.tab_id is None
    assert router.snapshot().state_for(CommandId.EXPORT_START).enabled


def test_export_preflight_owner_error_releases_uncommitted_global_lease(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "export-failure.movix").resolve())
    tab = workspace.observe().tabs[0]
    runtime = _BoundExportRuntime(tab, fail_on_start=True)
    router._bind_export_runtime(runtime)
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "export-start-failure",
            CommandId.EXPORT_START,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert initial.continuation is not None

    failed = router.continue_pending(
        continuation=initial.continuation,
        payload=_export_payload((tmp_path / "failure.mp4").resolve()),
    )

    assert failed.status is CommandResultStatus.OWNER_ERROR
    assert failed.owner_error is not None
    assert failed.owner_error.owner == "export"
    assert failed.owner_error.code == "preflight_failed"
    assert workspace.observe().export_slot.tab_id is None
    assert router.snapshot().state_for(CommandId.EXPORT_START).enabled


def test_export_cancel_terminal_retry_and_open_output_keep_exact_job_correlation(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "export-cycle.movix").resolve())
    tab = workspace.observe().tabs[0]
    runtime = _BoundExportRuntime(tab)
    router._bind_export_runtime(runtime)
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "export-cycle-start",
            CommandId.EXPORT_START,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert initial.continuation is not None
    started = router.continue_pending(
        continuation=initial.continuation,
        payload=_export_payload((tmp_path / "cycle.mp4").resolve()),
    )
    assert started.status is CommandResultStatus.PENDING

    cancel_target = router.snapshot().current_target
    assert cancel_target is not None
    cancelled = router.dispatch(
        WorkspaceCommandInvocation(
            "export-cycle-cancel",
            CommandId.EXPORT_CANCEL,
            router.snapshot().workspace_revision,
            target=cancel_target,
        )
    )
    assert cancelled.status is CommandResultStatus.PENDING
    assert runtime.calls.count(CommandId.EXPORT_CANCEL) == 1
    assert workspace.observe().export_slot.tab_id == tab.tab_id
    assert runtime.complete(router)
    retry_state = router.snapshot().state_for(CommandId.EXPORT_RETRY)
    assert retry_state.enabled

    retried = router.dispatch(
        WorkspaceCommandInvocation(
            "export-cycle-retry",
            CommandId.EXPORT_RETRY,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert retried.status is CommandResultStatus.PENDING
    assert runtime.calls.count(CommandId.EXPORT_RETRY) == 1
    assert runtime.retry_payload is None
    assert runtime.complete(router)
    output_state = router.snapshot().state_for(CommandId.EXPORT_OPEN_OUTPUT)
    assert output_state.enabled
    opened = router.dispatch(
        WorkspaceCommandInvocation(
            "export-cycle-open-output",
            CommandId.EXPORT_OPEN_OUTPUT,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert opened.status is CommandResultStatus.EFFECT_REQUIRED
    assert opened.shell_effect is not None
    assert opened.shell_effect.output_path == Path(runtime.output_path)


def _start_bound_export_task(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
    tmp_path: Path,
    name: str,
) -> tuple[object, _BoundExportRuntime]:
    _open_compiled(router, (tmp_path / f"{name}.movix").resolve())
    tab = workspace.observe().tabs[0]
    runtime = _BoundExportRuntime(tab)
    router._bind_export_runtime(runtime)
    workspace._bind_active_task(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
        runtime_id=tab.runtime_id,
        runtime_generation=tab.runtime_generation,
        port=runtime,
    )
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"{name}-start",
            CommandId.EXPORT_START,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert initial.continuation is not None
    started = router.continue_pending(
        continuation=initial.continuation,
        payload=_export_payload((tmp_path / f"{name}.mp4").resolve()),
    )
    assert started.status is CommandResultStatus.PENDING
    return tab, runtime


def _request_exact_close(workspace: Workspace, tab_id: str):
    state = workspace.observe()
    tab = next(item for item in state.tabs if item.tab_id == tab_id)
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


def test_active_export_close_return_restores_ready_and_keeps_task_running(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    tab, runtime = _start_bound_export_task(workspace, router, tmp_path, "return")

    pending = _request_exact_close(workspace, tab.tab_id)
    assert pending.status is WorkspaceLifecycleResultStatus.PENDING
    assert isinstance(pending.decision, CloseTaskDecision)
    assert pending.continuation is not None
    returned = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            task_action=CloseTaskAction.RETURN_TO_EDITING,
        )
    )

    assert returned.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert returned.workspace_state.tabs[0].status.value == "ready"
    assert returned.workspace_state.export_slot.tab_id == tab.tab_id
    assert runtime.active_job_id is not None
    assert runtime.task_actions == []
    runtime.complete(router)


@pytest.mark.parametrize(
    "action",
    (CloseTaskAction.WAIT, CloseTaskAction.CANCEL),
)
def test_active_export_close_wait_or_cancel_removes_only_after_exact_terminal(
    tmp_path: Path,
    action: CloseTaskAction,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    tab, runtime = _start_bound_export_task(
        workspace,
        router,
        tmp_path,
        action.value,
    )
    pending = _request_exact_close(workspace, tab.tab_id)
    assert isinstance(pending.decision, CloseTaskDecision)
    assert pending.continuation is not None

    waiting = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            task_action=action,
        )
    )

    assert waiting.status is WorkspaceLifecycleResultStatus.PENDING
    assert waiting.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    assert len(waiting.workspace_state.tabs) == 1
    assert waiting.workspace_state.tabs[0].status.value == "closing"
    assert workspace.observe().export_slot.tab_id == tab.tab_id
    assert runtime.task_actions == (
        [] if action is CloseTaskAction.WAIT else [ExitTaskAction.CANCEL]
    )
    assert runtime.complete(router)
    assert workspace.observe().tabs == ()
    assert workspace.observe().export_slot.tab_id is None
    assert not runtime.complete(router)


def test_active_export_terminal_releases_slot_once_then_retries_preview_teardown(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    tab, runtime = _start_bound_export_task(
        workspace,
        router,
        tmp_path,
        "preview-fail-once",
    )

    class FailOncePreviewTeardown:
        calls = 0

        def teardown_preview(self) -> None:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("active Export preview teardown failed")

    preview = FailOncePreviewTeardown()
    workspace._bind_preview_teardown(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
        runtime_id=tab.runtime_id,
        runtime_generation=tab.runtime_generation,
        port=preview,
    )
    pending = _request_exact_close(workspace, tab.tab_id)
    waiting = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            pending.continuation,
            task_action=CloseTaskAction.WAIT,
        )
    )
    assert waiting.status is WorkspaceLifecycleResultStatus.PENDING

    with pytest.raises(
        RuntimeError,
        match="active Export preview teardown failed",
    ):
        runtime.complete(router)

    stopped = workspace.observe()
    assert stopped.export_slot.tab_id is None
    assert stopped.tabs[0].status.value == "closing"
    operation_id = stopped.tabs[0].operation_id
    committed = workspace._retry_close_teardown(
        operation_id=operation_id,
        tab_id=stopped.tabs[0].tab_id,
        session_id=stopped.tabs[0].session_id,
        runtime_id=stopped.tabs[0].runtime_id,
        runtime_generation=stopped.tabs[0].runtime_generation,
    )

    assert committed.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert committed.workspace_state.tabs == ()
    assert committed.workspace_state.export_slot.tab_id is None
    assert preview.calls == 2
    assert not runtime.complete(router)
    assert workspace.observe().export_slot.tab_id is None


def _task_only_exit_plan(decision, action: ExitTaskAction) -> ExitWorkspacePlan:
    tab = decision.tabs[0]
    task = tab.tasks[0]
    return ExitWorkspacePlan(
        decision.workspace_id,
        decision.operation_id,
        decision.decision_id,
        (),
        (),
        (
            ExitTaskPlanItem(
                tab.tab_id,
                tab.runtime_id,
                task.task_observation_id,
                action,
            ),
        ),
    )


def test_active_export_aggregate_exit_overall_cancel_has_zero_task_side_effect(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    tab, runtime = _start_bound_export_task(workspace, router, tmp_path, "exit-return")
    initial = workspace.exit_workspace(
        ExitWorkspaceRequest(workspace.observe().workspace_revision)
    )
    assert initial.status is WorkspaceLifecycleResultStatus.PENDING
    assert initial.decision is not None and initial.continuation is not None
    assert initial.decision.tabs[0].tasks[0].kind is ExitTaskKind.EXPORT

    returned = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(initial.continuation, cancel=True)
    )

    assert returned.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert returned.workspace_state.status.value == "active"
    assert returned.workspace_state.tabs[0].tab_id == tab.tab_id
    assert runtime.task_actions == []
    assert workspace.observe().export_slot.tab_id == tab.tab_id
    runtime.complete(router)


@pytest.mark.parametrize("action", (ExitTaskAction.WAIT, ExitTaskAction.CANCEL))
def test_active_export_aggregate_exit_waits_for_exact_terminal(
    tmp_path: Path,
    action: ExitTaskAction,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _tab, runtime = _start_bound_export_task(
        workspace,
        router,
        tmp_path,
        f"exit-{action.value}",
    )
    initial = workspace.exit_workspace(
        ExitWorkspaceRequest(workspace.observe().workspace_revision)
    )
    assert initial.decision is not None and initial.continuation is not None

    pending = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            initial.continuation,
            exit_plan=_task_only_exit_plan(initial.decision, action),
        )
    )

    assert pending.status is WorkspaceLifecycleResultStatus.PENDING
    assert pending.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    assert len(workspace.observe().tabs) == 1
    assert runtime.task_actions == (
        [] if action is ExitTaskAction.WAIT else [ExitTaskAction.CANCEL]
    )
    assert workspace.observe().status.value == (
        "exit_preparing" if action is ExitTaskAction.WAIT else "exiting"
    )
    assert runtime.complete(router)
    assert workspace.observe().status.value == "closed"
    assert workspace.observe().tabs == ()


@pytest.mark.parametrize(
    ("dirty_decision", "expected_dirty"),
    (
        (ExitTabDecision.DISCARD, True),
        (ExitTabDecision.SAVE, False),
    ),
)
def test_dirty_active_export_close_resolves_dirty_before_task_and_return(
    tmp_path: Path,
    dirty_decision: ExitTabDecision,
    expected_dirty: bool,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    tab, runtime = _start_bound_export_task(
        workspace,
        router,
        tmp_path,
        f"dirty-{dirty_decision.value}",
    )
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    edited = session.execute_editing(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(ReplaceProgramSettingsEdit(_settings(1_280)),),
            name="Dirty during Export",
        )
    )
    assert edited.status is ProjectEditStatus.COMMITTED
    dirty = _request_exact_close(workspace, tab.tab_id)
    assert dirty.continuation is not None

    task = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            dirty.continuation,
            dirty_decision=dirty_decision,
        )
    )

    assert task.status is WorkspaceLifecycleResultStatus.PENDING
    assert isinstance(task.decision, CloseTaskDecision)
    assert task.continuation is not None
    returned = workspace.continue_lifecycle(
        ContinueWorkspaceLifecycleRequest(
            task.continuation,
            task_action=CloseTaskAction.RETURN_TO_EDITING,
        )
    )
    assert returned.status is WorkspaceLifecycleResultStatus.CANCELLED
    assert returned.workspace_state.tabs[0].is_dirty is expected_dirty
    assert runtime.active_job_id is not None
    runtime.complete(router)


def test_background_active_export_does_not_block_other_tab_close(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    tab_a, runtime = _start_bound_export_task(workspace, router, tmp_path, "owner-a")
    _open_compiled(router, (tmp_path / "independent-b.movix").resolve())
    tab_b = workspace.observe().tabs[1]

    closed_b = _request_exact_close(workspace, tab_b.tab_id)

    assert closed_b.status is WorkspaceLifecycleResultStatus.COMMITTED
    state = workspace.observe()
    assert tuple(tab.tab_id for tab in state.tabs) == (tab_a.tab_id,)
    assert state.export_slot.tab_id == tab_a.tab_id
    assert runtime.active_job_id is not None
    runtime.complete(router)


@pytest.mark.parametrize(
    ("clip_id", "expected"),
    (
        (
            "clip-video-1",
            (
                Fraction(0, 1),
                Fraction(0, 1),
                Fraction(1, 25),
                Fraction(11, 25),
            ),
        ),
        (
            "8b8cda5a-0d4a-4416-9b26-483f8c550d51",
            (
                Fraction(1, 25),
                Fraction(11, 25),
                Fraction(2, 25),
                Fraction(12, 25),
            ),
        ),
        (
            "854a3c7a-785c-4936-bfa5-e8122b676357",
            (
                Fraction(9, 25),
                Fraction(19, 25),
                Fraction(13, 25),
                Fraction(4, 5),
            ),
        ),
    ),
    ids=("first-video", "second-video", "third-audio"),
)
def test_opaque_timeline_drag_captures_exact_trim_bounds(
    clip_id: str,
    expected: tuple[Fraction, Fraction, Fraction, Fraction],
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_existing(
        router,
        Path("tests/fixtures/media/linked_av_project.movix.json"),
    )
    _owner, binding, target = _begin_timeline_drag(
        workspace,
        router,
        clip_id=clip_id,
    )

    bounds = binding.trim_bounds

    assert bounds.clip_id == clip_id
    assert (
        bounds.start_min.to_fraction(),
        bounds.start_max.to_fraction(),
        bounds.end_min.to_fraction(),
        bounds.end_max.to_fraction(),
    ) == expected
    assert _history_cursor(workspace, target) == 0


@pytest.mark.parametrize(
    ("clip_id", "primary_start"),
    (
        ("clip-video-1", Fraction(0)),
        ("8b8cda5a-0d4a-4416-9b26-483f8c550d51", Fraction(1, 25)),
        ("854a3c7a-785c-4936-bfa5-e8122b676357", Fraction(12, 25)),
    ),
    ids=("first", "middle", "last"),
)
def test_opaque_timeline_drag_freezes_move_plan_and_exact_candidate(
    clip_id: str,
    primary_start: Fraction,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_existing(
        router,
        Path("tests/fixtures/media/linked_av_project.movix.json"),
    )
    _owner, binding, target = _begin_timeline_drag(
        workspace,
        router,
        clip_id=clip_id,
    )

    plan = binding.move_plan
    assert plan.primary_clip_id == clip_id
    assert plan.primary_track_id in (
        target_track.track_id for target_track in plan.targets
    )
    primary = next(
        member for member in plan.members if member.clip_id == clip_id
    )
    # ``TE-REQ-056`` free drag visual: the press does not freeze a single
    # contiguous gap. The exact pointer time is evaluated as a release
    # candidate against the same final-state collision owner the commit uses.
    original = binding.move_candidate(
        plan.primary_track_id,
        primary.start,
    )
    assert original is not None
    assert original.blocker is None
    assert original.operation is not None
    assert (
        next(
            move.at
            for move in original.operation.moves
            if move.clip_id == clip_id
        )
        == primary.start
    )
    assert primary.start == Time.seconds(primary_start)
    # A candidate beyond the old successor gap is still evaluated exactly
    # instead of being clamped back to the press-time interval.  The bound
    # fixture's V1 clips are contiguous, so a target past the successor
    # reports the typed overlap for the exact requested time.
    beyond = binding.move_candidate(
        plan.primary_track_id,
        Time.seconds(Fraction(1, 1)),
    )
    assert beyond is not None
    assert beyond.blocker == "clip_overlap"
    assert beyond.operation is not None
    assert next(
        move.at for move in beyond.operation.moves if move.clip_id == clip_id
    ) == Time.seconds(Fraction(1, 1))
    assert _history_cursor(workspace, target) == 0


def test_opaque_timeline_drag_candidate_validates_target_collision(
    tmp_path: Path,
) -> None:
    document = json.loads(
        Path("tests/fixtures/media/linked_av_project.movix.json").read_text(
            encoding="utf-8"
        )
    )
    # The bound fixture keeps its composite Clips on the single V1 Track;
    # this scenario adds its own empty secondary MEDIA Track to validate the
    # collision rejection independently of the fixture's Track layout.
    secondary_track = {
        "id": "track-a1",
        "name": "A1",
        "kind": "media",
        "locked": False,
        "sync_locked": True,
        "muted": False,
        "soloed": False,
        "audio_level_db": {"numerator": 0, "denominator": 1},
        "metadata": {},
        "caption": None,
        "graphics": None,
        "items": [],
    }
    document["timeline"]["tracks"].append(secondary_track)
    secondary_items = secondary_track["items"]
    successor = copy.deepcopy(
        document["timeline"]["tracks"][0]["items"][0]
    )
    successor["id"] = "independent-successor"
    successor["name"] = "Independent successor"
    successor["primary_element_id"] = "independent-successor-element-v"
    successor["timeline_range"] = {
        "start": {"value": 15, "timescale": 25},
        "duration": {"value": 1, "timescale": 25},
    }
    for element in successor["elements"]:
        suffix = element["id"].rsplit("-", 1)[-1]
        element["id"] = f"independent-successor-element-{suffix}"
    secondary_items.append(successor)
    target_path = tmp_path / "composite-target-collision.movix.json"
    target_path.write_text(json.dumps(document), encoding="utf-8")

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_existing(router, target_path)
    _owner, binding, target = _begin_timeline_drag(
        workspace,
        router,
        clip_id="8b8cda5a-0d4a-4416-9b26-483f8c550d51",
    )

    plan = binding.move_plan
    legal = binding.move_candidate(
        "track-a1",
        Time.seconds(Fraction(1, 25)),
    )
    assert legal is not None
    assert legal.blocker is None
    # The exact pointer time [15/25,18/25) overlaps the secondary Track's
    # successor [15/25,16/25); the whole candidate is rejected, not snapped.
    blocked = binding.move_candidate(
        "track-a1",
        Time.seconds(Fraction(15, 25)),
    )
    assert blocked is not None
    assert blocked.blocker == "clip_overlap"
    assert _history_cursor(workspace, target) == 0


def test_opaque_timeline_drag_move_plan_remains_frozen_after_competing_edit(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "move-freeze.movix").resolve())
    _owner, binding, target = _begin_timeline_drag(workspace, router)
    before = binding.move_plan
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    observation = session.observe()
    competing = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(ReplaceProgramSettingsEdit(_settings(1_280)),),
            name="Competing edit",
        )
    )
    assert competing.status is ProjectEditStatus.COMMITTED

    assert binding.move_plan == before
    # The frozen plan is reusable for identity, but a stale revision yields no
    # candidate, so the drag cannot commit against the new revision.
    assert (
        binding.move_candidate(
            before.primary_track_id,
            Time.seconds(1),
        )
        is None
    )
    result = binding.commit(
        MoveClipIntent("clip-v1-001", Time.seconds(1))
    )
    assert not result.committed
    assert _history_cursor(workspace, target) == 1


@pytest.mark.parametrize(
    "intent",
    (
        MoveClipIntent("clip-v1-001", Time.seconds(1)),
        TrimClipStartIntent("clip-v1-001", Time.seconds(1)),
        TrimClipEndIntent("clip-v1-001", Time.seconds(3)),
    ),
    ids=("move", "trim-start", "trim-end"),
)
def test_opaque_timeline_drag_commits_each_typed_intent_exactly_once(
    tmp_path: Path,
    intent,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / f"{type(intent).__name__}.movix").resolve())
    _owner, binding, target = _begin_timeline_drag(workspace, router)

    first = binding.commit(intent)
    second = binding.commit(intent)

    assert first is second
    assert first.committed
    assert first.view_model is not None
    assert _history_cursor(workspace, target) == 1


def test_opaque_timeline_drag_switch_to_b_rejects_old_release_without_mutation(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "drag-a.movix").resolve())
    _owner, binding, target_a = _begin_timeline_drag(workspace, router)
    _create(router, (tmp_path / "drag-b.movix").resolve(), "B")
    target_b = router.snapshot().current_target
    assert target_b is not None and target_b.tab_id != target_a.tab_id

    result = binding.commit(MoveClipIntent("clip-v1-001", Time.seconds(1)))

    assert not result.committed
    assert _history_cursor(workspace, target_a) == 0
    assert _history_cursor(workspace, target_b) == 0
    assert workspace.observe().current_tab_id == target_b.tab_id


@pytest.mark.parametrize(
    "interaction",
    (
        {"modal_active": True},
        {"focus_scope": FocusScope.TEXT_INPUT, "ime_composing": True},
        {"focus_scope": FocusScope.GLOBAL},
        {
            "selected_clip_ids": (),
            "primary_clip_id": None,
        },
    ),
    ids=("modal", "ime", "focus-epoch", "selection-correlation"),
)
def test_opaque_timeline_drag_interaction_change_rejects_before_edit_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    interaction: dict[str, object],
) -> None:
    from movix.app.timeline_editing import TimelineEditCoordinator

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "interaction.movix").resolve())
    _owner, binding, target = _begin_timeline_drag(workspace, router)
    calls = 0
    execute = TimelineEditCoordinator._apply_drag_intent_at

    def record(*args, **kwargs):
        nonlocal calls
        calls += 1
        return execute(*args, **kwargs)

    monkeypatch.setattr(TimelineEditCoordinator, "_apply_drag_intent_at", record)
    router.update_interaction(
        target=router.snapshot().current_target,
        **interaction,
    )

    result = binding.commit(MoveClipIntent("clip-v1-001", Time.seconds(1)))

    assert not result.committed
    assert calls == 0
    assert _history_cursor(workspace, target) == 0


def test_opaque_timeline_drag_project_version_stale_adds_no_second_history_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app.timeline_editing import TimelineEditCoordinator

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "project-stale.movix").resolve())
    _owner, binding, target = _begin_timeline_drag(workspace, router)
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    observation = session.observe()
    competing = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(ReplaceProgramSettingsEdit(_settings(1_280)),),
            name="Competing edit",
        )
    )
    assert competing.status is ProjectEditStatus.COMMITTED
    calls = 0
    execute = TimelineEditCoordinator._apply_drag_intent_at

    def record(*args, **kwargs):
        nonlocal calls
        calls += 1
        return execute(*args, **kwargs)

    monkeypatch.setattr(TimelineEditCoordinator, "_apply_drag_intent_at", record)

    result = binding.commit(MoveClipIntent("clip-v1-001", Time.seconds(1)))

    assert not result.committed
    assert calls == 0
    assert _history_cursor(workspace, target) == 1


def test_opaque_timeline_drag_close_acceptance_rejects_before_edit_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app.timeline_editing import TimelineEditCoordinator

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "closing.movix").resolve())
    _owner, binding, target = _begin_timeline_drag(workspace, router)
    tab = workspace.observe().tabs[0]
    closed = workspace.close_tab(
        CloseProjectTabRequest(
            tab.tab_id,
            tab.session_id,
            workspace.observe().workspace_revision,
            tab.tab_revision,
            tab.session_revision,
            tab.runtime_id,
            tab.runtime_revision,
            tab.runtime_generation,
        )
    )
    assert closed.status is WorkspaceLifecycleResultStatus.COMMITTED
    calls = 0
    execute = TimelineEditCoordinator._apply_drag_intent_at

    def record(*args, **kwargs):
        nonlocal calls
        calls += 1
        return execute(*args, **kwargs)

    monkeypatch.setattr(TimelineEditCoordinator, "_apply_drag_intent_at", record)

    result = binding.commit(MoveClipIntent("clip-v1-001", Time.seconds(1)))

    assert not result.committed
    assert calls == 0
    assert workspace.observe().tabs == ()


def test_command_public_api_is_exact_and_package_root_is_unique() -> None:
    assert app.plan_magnetic_insert is magnetic_module.plan_magnetic_insert
    assert command_module.__all__ == list(COMMAND_PUBLIC_API)
    # Two more public names: the ordered Preview layer identity rules that the
    # Qt Program monitor consumes instead of keeping its own copy.
    assert len(app.__all__) == len(set(app.__all__)) == 470
    assert tuple(inspect.signature(WorkspaceCommandRouter).parameters) == ("workspace",)
    for name in COMMAND_PUBLIC_API:
        assert getattr(app, name) is getattr(command_module, name)
    assert not hasattr(command_module, "CommandStateCoordinator")


def test_command_owner_error_closed_set_is_exact() -> None:
    for owner in _COMMAND_OWNER_CLOSED_SET:
        assert CommandOwnerError(owner, "test_code", "test message").owner == owner

    for owner in ("", "project-format", "diagnostics", "project_format_extra"):
        with pytest.raises(ValueError, match="closed set"):
            CommandOwnerError(owner, "test_code", "test message")


@pytest.mark.parametrize(
    ("code", "safe_message"),
    tuple(_PROJECT_FORMAT_SAFE_MESSAGES.items()),
)
def test_project_format_owner_projection_preserves_code_and_safe_text(
    code: ProjectFormatErrorCode,
    safe_message: str,
) -> None:
    projected = command_module._owner_error_from_lifecycle(
        ProjectFormatError(
            code,
            "private lifecycle message",
            path="private.path",
        )
    )

    assert projected is not None
    assert projected.owner == "project_format"
    assert projected.code == code.value
    assert projected.phase == "lifecycle"
    assert projected.details == ()
    assert command_module._workspace_owner_error_text(projected) == safe_message


@pytest.mark.parametrize(
    ("case_name", "expected_code"),
    (
        ("legacy_v0.1", ProjectFormatErrorCode.UNSUPPORTED_SCHEMA),
        ("legacy_v0.2", ProjectFormatErrorCode.UNSUPPORTED_SCHEMA),
        ("legacy_v0.3", ProjectFormatErrorCode.UNSUPPORTED_SCHEMA),
        ("legacy_v0.4", ProjectFormatErrorCode.UNSUPPORTED_SCHEMA),
        ("invalid_json", ProjectFormatErrorCode.INVALID_JSON),
        ("missing_schema", ProjectFormatErrorCode.MISSING_FIELD),
        ("schema_type", ProjectFormatErrorCode.INVALID_FIELD),
        ("unknown_field", ProjectFormatErrorCode.UNKNOWN_FIELD),
        ("reference_error", ProjectFormatErrorCode.REFERENCE_ERROR),
        ("model_invalid", ProjectFormatErrorCode.MODEL_INVALID),
    ),
)
def test_project_format_open_router_returns_typed_owner_error_without_state_change(
    tmp_path: Path,
    case_name: str,
    expected_code: ProjectFormatErrorCode,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    valid_path = (tmp_path / f"valid-{case_name}.movix").resolve()
    assert _create(router, valid_path, "Existing").status is (
        CommandResultStatus.EXECUTED
    )

    before_workspace = workspace.observe()
    before_router = router.snapshot()
    tab = before_workspace.tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before_session = session.observe()
    operation_observations: list[dict[str, object]] = []
    caught_observations: list[dict[str, object]] = []

    class _Observer:
        def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_operation_failure(self, **kwargs) -> bool:
            operation_observations.append(kwargs)
            return True

        def _observe_workspace_caught_exception(self, **kwargs) -> bool:
            caught_observations.append(kwargs)
            return True

    router._bind_local_diagnostics_observer(_Observer())
    bad_path = (tmp_path / f"bad-{case_name}.movix").resolve()
    bad_path.write_text(
        _project_format_open_content(bad_path, case_name),
        encoding="utf-8",
    )

    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"open-format-error-{case_name}",
            CommandId.DOCUMENT_OPEN,
            before_router.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    assert initial.continuation is not None
    result = router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            bad_path,
            initial.origin.captured_workspace_revision,
        ),
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.owner_error is not None
    assert result.owner_error.owner == "project_format"
    assert result.owner_error.code == expected_code.value
    assert result.owner_error.phase == "lifecycle"
    assert result.owner_error.details == ()
    assert result.operation_error is None
    assert command_module._workspace_owner_error_text(result.owner_error) == (
        _PROJECT_FORMAT_SAFE_MESSAGES[expected_code]
    )
    assert (
        router._continuations[initial.continuation.token].state.value
        == "consumed"
    )

    after_workspace = workspace.observe()
    assert after_workspace.tabs == before_workspace.tabs
    assert after_workspace.current_tab_id == before_workspace.current_tab_id
    assert after_workspace.workspace_revision == before_workspace.workspace_revision
    assert after_workspace.status is before_workspace.status
    assert router.snapshot() == before_router
    after_session = session.observe()
    assert after_session.state == before_session.state
    assert after_session.semantic_snapshot == before_session.semantic_snapshot
    assert after_session.editing == before_session.editing
    assert workspace._reservations == {}
    assert workspace._pending_close == {}
    assert workspace._pending_task_close == {}
    assert workspace._pending_exit == {}
    assert workspace._exit_journal is None
    assert workspace._lifecycle_operations == {}

    assert len(operation_observations) == 1
    observation = operation_observations[0]
    assert observation["category"] == "workspace_operation_failure"
    assert observation["owner"] == "project_format"
    assert observation["code"] == expected_code.value
    assert observation["phase"] == "loading"
    assert observation["lifecycle"] == "rejected"
    assert observation["command"] == "document.open"
    assert "exception" not in observation
    assert caught_observations == []


def test_workspace_diagnostics_observer_binds_privately_once() -> None:
    router = WorkspaceCommandRouter(Workspace())

    class _Observer:
        def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_caught_exception(self, **_kwargs) -> bool:
            return True

    observer = _Observer()
    router._bind_local_diagnostics_observer(observer)
    assert router._local_diagnostics_observer is observer
    with pytest.raises(RuntimeError, match="already bound"):
        router._bind_local_diagnostics_observer(observer)


def test_registry_enum_reason_and_pending_sets_are_exact() -> None:
    definitions = command_module._COMMAND_DEFINITIONS
    registry = command_module._COMMAND_REGISTRY
    assert len(definitions) == len(registry) == len(CommandId) == 128
    assert tuple(item.command_id for item in definitions) == tuple(CommandId)
    assert tuple(registry) == tuple(CommandId)
    assert len({item.command_id for item in definitions}) == 128
    assert (
        sum(item.availability.value == "product" for item in definitions)
        == 124
    )
    assert sum(
        item.availability.value == "feature_unavailable" for item in definitions
    ) == 4
    assert not hasattr(CommandId, "VIEW_" + "MEDIA_PANEL")
    assert tuple(FocusScope) == (
        FocusScope.GLOBAL,
        FocusScope.TIMELINE,
        FocusScope.PREVIEW,
        FocusScope.TEXT_INPUT,
    )
    assert len(CommandShellEffectKind) == 9
    with pytest.raises(TypeError):
        registry[CommandId.DOCUMENT_NEW] = definitions[0]
    assert len(CommandReasonCode) == len(
        {item.value for item in CommandReasonCode}
    ) == 38
    assert len(WorkspaceCommandPendingKind) == 3


def test_timeline_viewport_commands_use_one_exact_target_effect_and_fit_gate(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "viewport.movix", "Viewport")
    initial = router.snapshot()
    target = initial.current_target
    assert target is not None
    router.update_interaction(
        target=target,
        focus_scope=FocusScope.TIMELINE,
    )
    initial = router.snapshot()
    target = initial.current_target
    assert target is not None
    for command_id in (
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        CommandId.VIEW_TIMELINE_FIT_SEQUENCE,
    ):
        state = initial.state_for(command_id)
        assert state.visible and state.enabled
        result = router.dispatch(
            WorkspaceCommandInvocation(
                f"{command_id.value}-effect",
                command_id,
                initial.workspace_revision,
                target=target,
            )
        )
        assert result.status is CommandResultStatus.EFFECT_REQUIRED
        assert result.shell_effect is not None
        assert (
            result.shell_effect.kind
            is CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT
        )
        assert result.shell_effect.origin.target == target
        assert not hasattr(result.shell_effect, "viewport_proposal")

    no_selection = initial.state_for(CommandId.VIEW_TIMELINE_FIT_SELECTION)
    assert no_selection.visible and not no_selection.enabled
    assert no_selection.reason_code is CommandReasonCode.NO_SELECTION
    before = router.snapshot()
    rejected = router.dispatch(
        WorkspaceCommandInvocation(
            "viewport-fit-selection-empty",
            CommandId.VIEW_TIMELINE_FIT_SELECTION,
            before.workspace_revision,
            target=target,
        )
    )
    assert rejected.status is CommandResultStatus.REJECTED
    assert rejected.shell_effect is None
    assert rejected.command_rejection is not None
    assert dict(rejected.command_rejection.details)["reason_code"] == (
        CommandReasonCode.NO_SELECTION.value
    )
    assert router.snapshot() == before

    router.update_interaction(
        target=target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=("clip-selected",),
        primary_clip_id="clip-selected",
    )
    selected = router.snapshot()
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "viewport-fit-selection-selected",
            CommandId.VIEW_TIMELINE_FIT_SELECTION,
            selected.workspace_revision,
            target=selected.current_target,
        )
    )
    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.shell_effect is not None
    assert (
        result.shell_effect.kind
        is CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT
    )
    assert not hasattr(result.shell_effect, "viewport_proposal")


@pytest.mark.parametrize(
    "interaction, reason_code",
    (
        ({"focus_scope": FocusScope.GLOBAL}, CommandReasonCode.FOCUS_OUTSIDE_SCOPE),
        ({"focus_scope": FocusScope.TEXT_INPUT}, CommandReasonCode.TEXT_INPUT_ACTIVE),
        (
            {
                "focus_scope": FocusScope.TEXT_INPUT,
                "ime_composing": True,
            },
            CommandReasonCode.IME_COMPOSING,
        ),
        ({"modal_active": True}, CommandReasonCode.MODAL_ACTIVE),
        (
            {"timeline_drag_active": True},
            CommandReasonCode.TIMELINE_DRAG_ACTIVE,
        ),
    ),
    ids=("outside-focus", "text", "ime", "modal", "drag"),
)
def test_timeline_viewport_interaction_gate_has_zero_effect(
    tmp_path: Path,
    interaction: dict[str, object],
    reason_code: CommandReasonCode,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "viewport-gate.movix", "Viewport gate")
    initial = router.snapshot()
    router.update_interaction(
        target=initial.current_target,
        focus_scope=FocusScope.TIMELINE,
    )
    ready = router.snapshot()
    router.update_interaction(target=ready.current_target, **interaction)
    blocked = router.snapshot()
    state = blocked.state_for(CommandId.VIEW_TIMELINE_ZOOM_IN)
    assert not state.enabled
    assert state.reason_code is reason_code

    result = router.dispatch(
        WorkspaceCommandInvocation(
            "viewport-interaction-gate",
            CommandId.VIEW_TIMELINE_ZOOM_IN,
            blocked.workspace_revision,
            target=blocked.current_target,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.shell_effect is None
    assert router.snapshot() == blocked


def test_timeline_viewport_acceptance_reads_one_coherent_instant(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One private viewport proposal is one coherent command read.

    A Timeline viewport proposal (a ``TE-REQ-039A`` follow pan step, a
    scrollbar drag or a zoom) changes no Project, selection, playhead or
    interaction state. Validating it used to read that unchanged state three
    times - a workspace snapshot for the target, a second coherent read for the
    projection that carries the gates, and a third one to re-derive the target
    for the caller - so one follow pan evaluated the whole command matrix three
    times. The acceptance now returns the exact target and the projection of
    the same instant from one read, and a stale identity or a blocked
    interaction still rejects from that same read with zero side effects.
    """

    from movix.core import TimeRange
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
        _TimelineViewportProposal,
    )

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "viewport-one-read.movix", "Viewport one read")
    router.update_interaction(
        target=router.snapshot().current_target,
        focus_scope=FocusScope.TIMELINE,
    )
    target = router.snapshot().current_target
    assert target is not None
    payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(3, 2),
        offset=(Fraction(40, 1), Fraction(12, 1)),
        logical_viewport_size=(Fraction(720, 1), Fraction(420, 1)),
        normalized_dpr=Fraction(5, 4),
        visible_time_range=TimeRange(
            Time.seconds(Fraction(4, 10)),
            Time.seconds(Fraction(24, 10)),
        ),
    )

    def proposal_for(
        *,
        runtime_generation: int | None = None,
    ) -> _TimelineViewportProposal:
        return _TimelineViewportProposal(
            payload=payload,
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=(
                target.runtime_generation
                if runtime_generation is None
                else runtime_generation
            ),
            base_viewport_revision=0,
            renderer_epoch=0,
            render_generation=0,
        )

    reads: list[int] = []
    original_coherent = (
        command_module._WorkspaceCommandProjectionOwner._coherent_workspace
    )

    def counted_coherent(self):
        reads.append(1)
        return original_coherent(self)

    monkeypatch.setattr(
        command_module._WorkspaceCommandProjectionOwner,
        "_coherent_workspace",
        counted_coherent,
    )

    del reads[:]
    accepted = router._accept_timeline_viewport_proposal(proposal_for())
    assert len(reads) == 1
    assert accepted is not None
    accepted_target, projection = accepted
    assert accepted_target == target
    assert projection.snapshot.tab_id == target.tab_id
    assert (
        projection.snapshot.command_revision
        == target.expected_command_revision
    )
    assert projection.interaction.focus_scope is FocusScope.TIMELINE

    del reads[:]
    assert (
        router._accept_timeline_viewport_proposal(
            proposal_for(runtime_generation=target.runtime_generation + 1)
        )
        is None
    )
    assert len(reads) == 1

    router.update_interaction(target=target, modal_active=True)
    del reads[:]
    assert router._accept_timeline_viewport_proposal(proposal_for()) is None
    assert len(reads) == 1
    zoom_in = router.snapshot().state_for(CommandId.VIEW_TIMELINE_ZOOM_IN)
    assert zoom_in.enabled is False


def test_timeline_viewport_publish_rejects_change_after_accept(
    tmp_path: Path,
) -> None:
    """An accepted viewport projection is re-confirmed before it publishes.

    The acceptance and the publish are two steps of one event handler, but the
    viewport must not assume that nothing can happen in between. An
    interaction or focus revision change, a newer publication of the tab and a
    real edit all invalidate the accepted projection, after which the proposal
    publishes nothing and leaves Project, history and dirty untouched. An
    unchanged state still confirms, and the confirmation itself reads no
    Project beyond one plain ``Workspace.observe()``.
    """

    from movix.core import TimeRange
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
        _TimelineViewportProposal,
    )

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "viewport-race.movix", "Viewport race")
    router.update_interaction(
        target=router.snapshot().current_target,
        focus_scope=FocusScope.TIMELINE,
    )
    payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(3, 2),
        offset=(Fraction(40, 1), Fraction(12, 1)),
        logical_viewport_size=(Fraction(720, 1), Fraction(420, 1)),
        normalized_dpr=Fraction(5, 4),
        visible_time_range=TimeRange(
            Time.seconds(Fraction(4, 10)),
            Time.seconds(Fraction(24, 10)),
        ),
    )

    def current_target() -> WorkspaceCommandTarget:
        target = router.snapshot().current_target
        assert target is not None
        return target

    def proposal(target: WorkspaceCommandTarget) -> _TimelineViewportProposal:
        return _TimelineViewportProposal(
            payload=payload,
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
            base_viewport_revision=0,
            renderer_epoch=0,
            render_generation=0,
        )

    def accept() -> tuple[WorkspaceCommandTarget, object]:
        target = current_target()
        accepted = router._accept_timeline_viewport_proposal(proposal(target))
        assert accepted is not None
        return accepted

    def project_fingerprint() -> tuple[object, ...]:
        state = workspace.observe()
        tab = next(item for item in state.tabs if item.is_current)
        session = workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        ).observe()
        return (
            state.current_tab_id,
            session.state.project_revision,
            session.state.is_dirty,
            session.editing.history,
        )

    # Nothing changed between accept and publish: the projection confirms.
    target, projection = accept()
    before = project_fingerprint()
    assert (
        router._confirm_timeline_viewport_projection(target, projection)
        is not None
    )
    assert project_fingerprint() == before

    # An interaction revision change (a modal opening in the same turn).
    router.update_interaction(target=target, modal_active=True)
    assert (
        router._confirm_timeline_viewport_projection(target, projection) is None
    )
    router.update_interaction(target=current_target(), modal_active=False)

    # A newer publication of the same tab, even without a semantic change.
    router.snapshot()
    assert (
        router._confirm_timeline_viewport_projection(target, projection) is None
    )

    # A real edit between accept and publish.
    target, projection = accept()
    edited_at = project_fingerprint()
    edited = router.dispatch(
        WorkspaceCommandInvocation(
            "viewport-race-edit",
            CommandId.EDIT_ADD_TRACK,
            router.snapshot().workspace_revision,
            target=target,
            payload=AddTrackCommandPayload(kind=TrackKind.MEDIA, name="V3"),
        )
    )
    assert edited.status is CommandResultStatus.EXECUTED
    after_edit = project_fingerprint()
    assert after_edit[1] != edited_at[1]
    assert (
        router._confirm_timeline_viewport_projection(target, projection) is None
    )
    assert project_fingerprint() == after_edit

    # A tab switch: the accepted projection no longer names the current tab.
    target, projection = accept()
    _create(router, tmp_path / "viewport-race-b.movix", "Viewport race B")
    assert (
        router._confirm_timeline_viewport_projection(target, projection) is None
    )


def test_timeline_viewport_stale_target_has_zero_effect(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "viewport-stale-a.movix", "Viewport A")
    target_a = router.snapshot().current_target
    assert target_a is not None
    router.update_interaction(
        target=target_a,
        focus_scope=FocusScope.TIMELINE,
    )
    target_a = router.snapshot().current_target
    assert target_a is not None
    _create(router, tmp_path / "viewport-stale-b.movix", "Viewport B")
    before = router.snapshot()

    result = router.dispatch(
        WorkspaceCommandInvocation(
            "viewport-stale-target",
            CommandId.VIEW_TIMELINE_ZOOM_IN,
            before.workspace_revision,
            target=target_a,
        )
    )

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.shell_effect is None
    assert router.snapshot() == before


def test_preview_runtime_binding_routes_exact_owner_and_publishes_fresh_c(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "preview-a.movix", "A")
    tab_a = workspace.observe().tabs[0]
    runtime_a = _BoundPreviewRuntime(tab_a)
    router._bind_preview_runtime(runtime_a)
    _create(router, tmp_path / "preview-b.movix", "B")
    tab_b = workspace.observe().tabs[1]
    runtime_b = _BoundPreviewRuntime(tab_b)
    router._bind_preview_runtime(runtime_b)
    workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            tab_a.tab_id,
            workspace.observe().workspace_revision,
        )
    )
    target = router.snapshot().current_target
    assert target is not None
    router.update_interaction(target=target, focus_scope=FocusScope.PREVIEW)
    target = router.snapshot().current_target
    assert target is not None

    result = router.dispatch(
        WorkspaceCommandInvocation(
            "preview-toggle-a",
            CommandId.PLAYBACK_TOGGLE,
            router.snapshot().workspace_revision,
            target=target,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert runtime_a.calls == [CommandId.PLAYBACK_TOGGLE]
    assert runtime_b.calls == []
    assert result.target_snapshot is not None
    assert result.target_snapshot.state_for(CommandId.PLAYBACK_TOGGLE).checked
    assert result.target_snapshot.state_for(CommandId.PLAYBACK_BEGIN).enabled
    workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            tab_b.tab_id,
            workspace.observe().workspace_revision,
        )
    )
    stale = router.dispatch(
        WorkspaceCommandInvocation(
            "preview-stale-a",
            CommandId.PLAYBACK_TOGGLE,
            router.snapshot().workspace_revision,
            target=target,
        )
    )
    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert runtime_a.calls == [CommandId.PLAYBACK_TOGGLE]
    assert runtime_b.calls == []


def test_preview_retry_projects_typed_owner_error_without_message_parsing(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "preview-error.movix", "Error")
    tab = workspace.observe().tabs[0]
    runtime = _BoundPreviewRuntime(tab, error_on_retry=True)
    runtime.status = PlaybackStatus.ERROR
    router._bind_preview_runtime(runtime)
    target = router.snapshot().current_target
    assert target is not None
    router.update_interaction(target=target, focus_scope=FocusScope.PREVIEW)
    target = router.snapshot().current_target
    assert target is not None

    result = router.dispatch(
        WorkspaceCommandInvocation(
            "preview-retry-error",
            CommandId.PLAYBACK_RETRY,
            router.snapshot().workspace_revision,
            target=target,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.owner_error is not None
    assert result.owner_error.owner == "preview"
    assert result.owner_error.code == "media_decode_failed"
    assert result.owner_error.phase == PlaybackErrorKind.MEDIA.value
    assert runtime.calls == [CommandId.PLAYBACK_RETRY]


def test_program_settings_command_definition_and_order_are_exact() -> None:
    command_ids = tuple(CommandId)
    index = command_ids.index(CommandId.EDIT_APPLY_PROGRAM_SETTINGS)
    assert command_ids[index - 41] is CommandId.EDIT_SET_TRACK_SYNC_LOCK
    assert command_ids[index - 40] is CommandId.EDIT_SET_TRACK_MUTE
    assert command_ids[index - 39] is CommandId.EDIT_SET_TRACK_SOLO
    assert command_ids[index - 38] is CommandId.EDIT_SET_CLIP_MUTE
    assert command_ids[index - 37] is CommandId.EDIT_SET_AUDIO_MIX
    assert command_ids[index - 36] is CommandId.EDIT_SET_AUDIO_EFFECTS
    assert (
        command_ids[index - 35]
        is CommandId.EDIT_SET_PROGRAM_AUDIO_LIMITER
    )
    assert command_ids[index - 34] is CommandId.EDIT_SET_CLIP_TRANSFORM
    assert command_ids[index - 33] is CommandId.EDIT_SET_CLIPS_TRANSFORM
    assert command_ids[index - 32] is CommandId.EDIT_SET_CLIP_OPACITY
    assert command_ids[index - 31] is CommandId.EDIT_SET_CLIP_MIRROR
    assert command_ids[index - 30] is CommandId.EDIT_SET_CLIP_BLEND_MODE
    assert command_ids[index - 29] is CommandId.EDIT_SET_CLIP_COLOR
    assert (
        command_ids[index - 27]
        is CommandId.EDIT_SET_VIDEO_COLOR_INTERPRETATION
    )
    assert (
        command_ids[index - 26]
        is CommandId.EDIT_REMOVE_VIDEO_COLOR_INTERPRETATION
    )
    assert command_ids[index - 25] is CommandId.EDIT_ADD_CLIP_KEYFRAME
    assert command_ids[index - 24] is CommandId.EDIT_UPDATE_CLIP_KEYFRAME
    assert command_ids[index - 23] is CommandId.EDIT_MOVE_CLIP_KEYFRAME
    assert (
        command_ids[index - 22]
        is CommandId.EDIT_SET_CLIP_KEYFRAME_INTERPOLATION
    )
    assert command_ids[index - 21] is CommandId.EDIT_REMOVE_CLIP_KEYFRAME
    assert command_ids[index - 20] is CommandId.EDIT_RESET_CLIP_COMPOSITING
    assert command_ids[index - 19] is CommandId.EDIT_ADD_CLIP_EFFECT
    assert command_ids[index - 18] is CommandId.EDIT_SET_CLIP_EFFECT_PARAMS
    assert command_ids[index - 17] is CommandId.EDIT_SET_CLIP_EFFECT_RANGE
    assert command_ids[index - 16] is CommandId.EDIT_SET_CLIP_EFFECT_ENABLED
    assert command_ids[index - 15] is CommandId.EDIT_MOVE_CLIP_EFFECT
    assert command_ids[index - 14] is CommandId.EDIT_SET_CLIP_EFFECT_MASK
    assert command_ids[index - 13] is CommandId.EDIT_REMOVE_CLIP_EFFECT_MASK
    assert command_ids[index - 12] is CommandId.EDIT_RESET_CLIP_EFFECT_MASK
    assert command_ids[index - 11] is CommandId.EDIT_RESET_CLIP_EFFECT
    assert command_ids[index - 10] is CommandId.EDIT_REMOVE_CLIP_EFFECT
    assert command_ids[index - 9] is CommandId.EDIT_ADD_TRANSITION
    assert command_ids[index - 8] is CommandId.EDIT_UPDATE_TRANSITION
    assert command_ids[index - 7] is CommandId.EDIT_DELETE_TRANSITION
    assert command_ids[index - 6] is CommandId.EDIT_SET_MAIN_TRACK
    assert command_ids[index - 5] is CommandId.EDIT_ADD_MARKER
    assert command_ids[index - 4] is CommandId.EDIT_MOVE_MARKER
    assert command_ids[index - 3] is CommandId.EDIT_RENAME_MARKER
    assert command_ids[index - 2] is CommandId.EDIT_RECOLOR_MARKER
    assert command_ids[index - 1] is CommandId.EDIT_DELETE_MARKER
    assert command_ids[index + 1] is CommandId.EDIT_APPEND
    assert command_ids[index + 2] is CommandId.EDIT_INSERT
    assert command_ids[index + 3] is CommandId.EDIT_OVERWRITE
    assert command_ids[index + 4] is CommandId.EDIT_PLACE
    assert command_ids[index + 5] is CommandId.VIEW_TIMELINE_ZOOM_IN
    definition = command_module._COMMAND_REGISTRY[
        CommandId.EDIT_APPLY_PROGRAM_SETTINGS
    ]
    assert definition.scope is WorkspaceCommandScope.CURRENT_TAB
    assert definition.focus_requirement is None
    assert definition.explicit_target_policy.value == "exact_local"
    assert definition.initial_payload_types == (ProgramSettings,)
    assert definition.resume_payload_types == ()
    assert definition.handler_family == "editing.replace_program_settings"
    assert {gate.value for gate in definition.required_gates} == {
        "target_command_accepting",
        "target_persistent_mutation_open",
    }
    assert definition.availability.value == "product"
    assert definition.state_fact_family == "program_settings_apply"
    assert definition.lifecycle_policy_family == "edit"
    assert definition.repeat_policy.value == "ignore_autorepeat"
    assert definition.result_family == "project_edit"


def test_track_commands_are_exact_local_product_project_edits() -> None:
    command_ids = tuple(CommandId)
    rename_index = command_ids.index(CommandId.EDIT_RENAME_TRACK)
    assert command_ids[rename_index - 1] is CommandId.EDIT_DETACH
    assert command_ids[rename_index - 2] is CommandId.EDIT_DELETE
    assert command_ids[rename_index + 1] is CommandId.EDIT_REORDER_TRACK
    assert command_ids[rename_index + 2] is CommandId.EDIT_ADD_TRACK
    assert command_ids[rename_index + 3] is CommandId.EDIT_REMOVE_TRACK
    assert command_ids[rename_index + 4] is CommandId.EDIT_SET_TRACK_LOCK
    assert command_ids[rename_index + 5] is CommandId.EDIT_SET_TRACK_SYNC_LOCK
    assert command_ids[rename_index + 6] is CommandId.EDIT_SET_TRACK_MUTE
    assert command_ids[rename_index + 7] is CommandId.EDIT_SET_TRACK_SOLO
    assert command_ids[rename_index + 8] is CommandId.EDIT_SET_CLIP_MUTE
    for command_id, payload_type, handler_family in (
        (
            CommandId.EDIT_RENAME_TRACK,
            RenameTrackCommandPayload,
            "editing.rename_track",
        ),
        (
            CommandId.EDIT_REORDER_TRACK,
            ReorderTrackCommandPayload,
            "editing.reorder_track",
        ),
        (
            CommandId.EDIT_ADD_TRACK,
            AddTrackCommandPayload,
            "editing.add_track",
        ),
        (
            CommandId.EDIT_REMOVE_TRACK,
            RemoveTrackCommandPayload,
            "editing.remove_track",
        ),
        (
            CommandId.EDIT_SET_TRACK_LOCK,
            SetTrackLockCommandPayload,
            "editing.set_track_locked",
        ),
        (
            CommandId.EDIT_SET_TRACK_SYNC_LOCK,
            SetTrackSyncLockCommandPayload,
            "editing.set_track_sync_locked",
        ),
        (
            CommandId.EDIT_SET_TRACK_MUTE,
            SetTrackMuteCommandPayload,
            "editing.set_track_mute",
        ),
        (
            CommandId.EDIT_SET_TRACK_SOLO,
            SetTrackSoloCommandPayload,
            "editing.set_track_solo",
        ),
    ):
        definition = command_module._COMMAND_REGISTRY[command_id]
        assert definition.scope is WorkspaceCommandScope.CURRENT_TAB
        assert definition.focus_requirement is None
        assert definition.explicit_target_policy.value == "exact_local"
        assert definition.initial_payload_types == (payload_type,)
        assert definition.resume_payload_types == ()
        assert definition.handler_family == handler_family
        assert {gate.value for gate in definition.required_gates} == {
            "target_command_accepting",
            "target_persistent_mutation_open",
        }
        assert definition.availability.value == "product"
        assert definition.state_fact_family == "timeline_track"
        assert definition.lifecycle_policy_family == "edit"
        assert definition.result_family == "project_edit"


def test_track_command_payloads_validate_closed_shapes() -> None:
    assert RenameTrackCommandPayload("track-v1", "Primary") == (
        RenameTrackCommandPayload("track-v1", "Primary")
    )
    assert ReorderTrackCommandPayload("track-v1", 0) == (
        ReorderTrackCommandPayload("track-v1", 0)
    )
    assert AddTrackCommandPayload(TrackKind.MEDIA, "V2") == (
        AddTrackCommandPayload(TrackKind.MEDIA, "V2")
    )
    assert RemoveTrackCommandPayload("track-v1") == (
        RemoveTrackCommandPayload("track-v1")
    )
    assert SetTrackLockCommandPayload("track-v1", True) == (
        SetTrackLockCommandPayload("track-v1", True)
    )
    assert SetTrackSyncLockCommandPayload("track-v1", False) == (
        SetTrackSyncLockCommandPayload("track-v1", False)
    )
    assert SetTrackMuteCommandPayload("track-a1", True) == (
        SetTrackMuteCommandPayload("track-a1", True)
    )
    assert SetTrackSoloCommandPayload("track-a1", False) == (
        SetTrackSoloCommandPayload("track-a1", False)
    )
    assert SetClipMuteCommandPayload(True) == SetClipMuteCommandPayload(True)
    with pytest.raises(TypeError):
        RenameTrackCommandPayload("track-v1", None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SetTrackLockCommandPayload("track-v1", 1)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SetTrackSyncLockCommandPayload("track-v1", 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SetTrackMuteCommandPayload("track-a1", 1)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SetTrackSoloCommandPayload("track-a1", 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SetClipMuteCommandPayload(1)  # type: ignore[arg-type]
    with pytest.raises((TypeError, ValueError)):
        ReorderTrackCommandPayload("track-v1", True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ReorderTrackCommandPayload("track-v1", -1)
    with pytest.raises(TypeError):
        AddTrackCommandPayload("video")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        AddTrackCommandPayload(TrackKind.MEDIA, "")
    with pytest.raises(ValueError):
        RemoveTrackCommandPayload("")


def test_clip_compositing_commands_commit_noop_reject_and_stale(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "clip-compositing.movix")
    target = router.snapshot().current_target
    assert target is not None
    router.update_interaction(target=target, focus_scope=FocusScope.PREVIEW)
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    project = session.observe().project
    clip_id = next(
        clip.id
        for track in project.timeline.tracks
        for clip in track.items
        if clip.compositing is not None
    )

    def dispatch(command_id: CommandId, payload: object):
        snapshot = router.snapshot()
        assert snapshot.current_target is not None
        return router.dispatch(
            WorkspaceCommandInvocation(
                f"{command_id.value}-{snapshot.command_revision}",
                command_id,
                snapshot.workspace_revision,
                target=snapshot.current_target,
                payload=payload,
            )
        )

    before = session.observe()
    transform = ClipTransform(
        position_x=Fraction(-3, 2),
        position_y=Fraction(5, 4),
        scale=Fraction(3, 2),
        rotation_degrees_cw=Fraction(45, 2),
    )
    committed = dispatch(
        CommandId.EDIT_SET_CLIP_TRANSFORM,
        SetClipTransformCommandPayload(clip_id, transform),
    )
    after_transform = session.observe()
    assert committed.status is CommandResultStatus.EXECUTED
    assert committed.project_edit_result is not None
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert (
        after_transform.project.timeline.get_clip(clip_id).compositing.transform
        == transform
    )
    assert after_transform.state.project_revision == (
        before.state.project_revision + 1
    )
    assert after_transform.editing.history.entry_count == 1
    assert after_transform.state.is_dirty

    opacity = dispatch(
        CommandId.EDIT_SET_CLIP_OPACITY,
        SetClipOpacityCommandPayload(clip_id, Fraction(1, 3)),
    )
    after_opacity = session.observe()
    assert opacity.status is CommandResultStatus.EXECUTED
    assert opacity.project_edit_result.status is ProjectEditStatus.COMMITTED
    compositing = after_opacity.project.timeline.get_clip(clip_id).compositing
    assert compositing.opacity == Fraction(1, 3)
    assert compositing.transform == transform
    assert compositing.blend_mode is ClipBlendMode.NORMAL
    assert after_opacity.editing.history.entry_count == 2

    blend = dispatch(
        CommandId.EDIT_SET_CLIP_BLEND_MODE,
        SetClipBlendModeCommandPayload(clip_id, ClipBlendMode.SCREEN),
    )
    after_blend = session.observe()
    assert blend.status is CommandResultStatus.EXECUTED
    assert blend.project_edit_result.status is ProjectEditStatus.COMMITTED
    compositing = after_blend.project.timeline.get_clip(clip_id).compositing
    assert compositing.blend_mode is ClipBlendMode.SCREEN
    assert compositing.opacity == Fraction(1, 3)
    assert compositing.transform == transform
    assert after_blend.editing.history.entry_count == 3

    no_op = dispatch(
        CommandId.EDIT_SET_CLIP_BLEND_MODE,
        SetClipBlendModeCommandPayload(clip_id, ClipBlendMode.SCREEN),
    )
    after_no_op = session.observe()
    assert no_op.status is CommandResultStatus.EXECUTED
    assert no_op.project_edit_result.status is ProjectEditStatus.NO_OP
    assert after_no_op.state == after_blend.state
    assert after_no_op.editing == after_blend.editing

    missing = dispatch(
        CommandId.EDIT_SET_CLIP_TRANSFORM,
        SetClipTransformCommandPayload("missing-clip", transform),
    )
    assert missing.status is CommandResultStatus.REJECTED
    assert session.observe().state == after_no_op.state

    stale = router.dispatch(
        WorkspaceCommandInvocation(
            "stale-clip-transform",
            CommandId.EDIT_SET_CLIP_TRANSFORM,
            router.snapshot().workspace_revision,
            target=target,
            payload=SetClipTransformCommandPayload(clip_id, ClipTransform()),
        )
    )
    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert session.observe().state == after_no_op.state

    with pytest.raises(TypeError):
        SetClipTransformCommandPayload(clip_id, object())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SetClipOpacityCommandPayload(clip_id, 0.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SetClipOpacityCommandPayload(clip_id, Fraction(3, 2))
    with pytest.raises(TypeError):
        SetClipBlendModeCommandPayload(clip_id, "screen")  # type: ignore[arg-type]


def test_track_router_rename_reorder_noop_rejection_and_stale_are_atomic(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_two_video_tracks(router, tmp_path / "track-commands.movix")
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )

    def dispatch(command_id: CommandId, payload: object):
        snapshot = router.snapshot()
        assert snapshot.current_target is not None
        return router.dispatch(
            WorkspaceCommandInvocation(
                f"{command_id.value}-{snapshot.command_revision}",
                command_id,
                snapshot.workspace_revision,
                target=snapshot.current_target,
                payload=payload,
            )
        )

    before = session.observe()
    renamed = dispatch(
        CommandId.EDIT_RENAME_TRACK,
        RenameTrackCommandPayload("track-v1", "Primary video"),
    )
    after_rename = session.observe()
    assert renamed.status is CommandResultStatus.EXECUTED
    assert renamed.project_edit_result is not None
    assert renamed.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert after_rename.project.timeline.get_track("track-v1").name == (
        "Primary video"
    )
    assert after_rename.state.project_revision == (
        before.state.project_revision + 1
    )
    assert after_rename.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert after_rename.state.is_dirty

    reordered = dispatch(
        CommandId.EDIT_REORDER_TRACK,
        ReorderTrackCommandPayload("track-v2", 0),
    )
    after_reorder = session.observe()
    assert reordered.status is CommandResultStatus.EXECUTED
    assert reordered.project_edit_result is not None
    assert reordered.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert tuple(
        track.id
        for track in after_reorder.project.timeline.tracks
        if track.kind.value == "media"
    ) == ("track-v2", "track-v1", "track-a1")
    assert after_reorder.state.project_revision == (
        after_rename.state.project_revision + 1
    )
    assert after_reorder.editing.history.entry_count == (
        after_rename.editing.history.entry_count + 1
    )

    no_op = dispatch(
        CommandId.EDIT_RENAME_TRACK,
        RenameTrackCommandPayload("track-v1", "Primary video"),
    )
    after_no_op = session.observe()
    assert no_op.status is CommandResultStatus.EXECUTED
    assert no_op.project_edit_result is not None
    assert no_op.project_edit_result.status is ProjectEditStatus.NO_OP
    assert after_no_op.state == after_reorder.state
    assert after_no_op.editing == after_reorder.editing

    rejected = dispatch(
        CommandId.EDIT_REORDER_TRACK,
        ReorderTrackCommandPayload("track-v2", 99),
    )
    after_rejection = session.observe()
    assert rejected.status is CommandResultStatus.OWNER_ERROR
    assert rejected.owner_error is not None
    assert rejected.owner_error.owner == "editing"
    assert rejected.owner_error.code == "transaction_failed"
    assert after_rejection.state == after_no_op.state
    assert after_rejection.editing == after_no_op.editing

    stale = router.dispatch(
        WorkspaceCommandInvocation(
            "stale-track-rename",
            CommandId.EDIT_RENAME_TRACK,
            router.snapshot().workspace_revision,
            target=target,
            payload=RenameTrackCommandPayload("track-v1", "Stale"),
        )
    )
    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert session.observe().state == after_rejection.state


def test_track_router_add_remove_and_cause_code_details_are_exact(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_two_video_tracks(router, tmp_path / "track-add-remove-router.movix")
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )

    def dispatch(
        command_id: CommandId,
        payload: object,
    ) -> WorkspaceCommandResult:
        snapshot = router.snapshot()
        assert snapshot.current_target is not None
        return router.dispatch(
            WorkspaceCommandInvocation(
                f"{command_id.value}-{snapshot.command_revision}",
                command_id,
                snapshot.workspace_revision,
                target=snapshot.current_target,
                payload=payload,
            )
        )

    # 1. Successful Add Video Track
    added = dispatch(
        CommandId.EDIT_ADD_TRACK,
        AddTrackCommandPayload(kind=TrackKind.MEDIA, name="V3"),
    )
    assert added.status is CommandResultStatus.EXECUTED
    assert added.project_edit_result is not None
    assert added.project_edit_result.status is ProjectEditStatus.COMMITTED
    tracks = session.observe().project.timeline.tracks
    assert any(t.name == "V3" for t in tracks)

    # 2. Reject Remove of non-existent track -> cause_code is "entity_not_found"
    missing = dispatch(
        CommandId.EDIT_REMOVE_TRACK,
        RemoveTrackCommandPayload(track_id="non-existent-track"),
    )
    assert missing.status is CommandResultStatus.OWNER_ERROR
    assert missing.owner_error is not None
    assert missing.owner_error.owner == "editing"
    assert missing.owner_error.code == "transaction_failed"
    assert missing.owner_error.details == (("cause_code", "entity_not_found"),)
    missing_details = dict(missing.owner_error.details)
    assert missing_details["cause_code"] == "entity_not_found"
    assert missing_details["cause_code"] != "entity_in_use"

    # 3. Reject Remove of non-empty track-v1 -> cause_code is "entity_in_use"
    non_empty = dispatch(
        CommandId.EDIT_REMOVE_TRACK,
        RemoveTrackCommandPayload(track_id="track-v1"),
    )
    assert non_empty.status is CommandResultStatus.OWNER_ERROR
    assert non_empty.owner_error is not None
    assert non_empty.owner_error.owner == "editing"
    assert non_empty.owner_error.code == "transaction_failed"
    assert non_empty.owner_error.details == (("cause_code", "entity_in_use"),)
    non_empty_details = dict(non_empty.owner_error.details)
    assert non_empty_details["cause_code"] == "entity_in_use"
    assert non_empty_details["cause_code"] != "entity_not_found"

    # 4. Successful Remove of empty track-v2
    removed = dispatch(
        CommandId.EDIT_REMOVE_TRACK,
        RemoveTrackCommandPayload(track_id="track-v2"),
    )
    assert removed.status is CommandResultStatus.EXECUTED
    assert removed.project_edit_result is not None
    assert removed.project_edit_result.status is ProjectEditStatus.COMMITTED
    remaining_ids = {t.id for t in session.observe().project.timeline.tracks}
    assert "track-v2" not in remaining_ids


def test_track_commands_follow_modal_ime_and_drag_gates(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "track-gates.movix")
    target = router.snapshot().current_target
    assert target is not None
    for changes, reason in (
        ({"modal_active": True}, CommandReasonCode.MODAL_ACTIVE),
        (
            {
                "focus_scope": FocusScope.TEXT_INPUT,
                "ime_composing": True,
            },
            CommandReasonCode.IME_COMPOSING,
        ),
        (
            {"ime_composing": False, "timeline_drag_active": True},
            CommandReasonCode.TIMELINE_DRAG_ACTIVE,
        ),
    ):
        router.update_interaction(target=target, **changes)
        snapshot = router.snapshot()
        target = snapshot.current_target
        assert target is not None
        for command_id in (
            CommandId.EDIT_RENAME_TRACK,
            CommandId.EDIT_REORDER_TRACK,
            CommandId.EDIT_ADD_TRACK,
            CommandId.EDIT_REMOVE_TRACK,
        ):
            assert snapshot.state_for(command_id).reason_code is reason
        router.update_interaction(
            target=target,
            modal_active=False,
            ime_composing=False,
            timeline_drag_active=False,
            focus_scope=FocusScope.TIMELINE,
        )
        target = router.snapshot().current_target
        assert target is not None


def test_delayed_track_header_target_does_not_redirect_from_a_to_b(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "track-a.movix")
    a = workspace.observe().tabs[0]
    a_target = router.snapshot().current_target
    assert a_target is not None
    a_session = workspace.get_project_session(
        tab_id=a.tab_id,
        session_id=a.session_id,
    )
    _open_compiled(router, tmp_path / "track-b.movix")
    b = workspace.observe().tabs[1]
    b_session = workspace.get_project_session(
        tab_id=b.tab_id,
        session_id=b.session_id,
    )
    a_before = a_session.observe()
    b_before = b_session.observe()

    result = router.dispatch(
        WorkspaceCommandInvocation(
            "delayed-a-track-rename",
            CommandId.EDIT_RENAME_TRACK,
            router.snapshot().workspace_revision,
            target=a_target,
            payload=RenameTrackCommandPayload("track-v1", "Wrong tab"),
        )
    )

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert a_session.observe().state == a_before.state
    assert a_session.observe().semantic_snapshot == a_before.semantic_snapshot
    assert b_session.observe().state == b_before.state
    assert b_session.observe().semantic_snapshot == b_before.semantic_snapshot


def test_program_settings_payload_rejection_is_typed_and_calls_no_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "payload.movix", "Payload")
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    editing = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).editing
    calls = []
    monkeypatch.setattr(
        type(editing),
        "execute",
        lambda self, request: calls.append(request),
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "invalid-program-settings",
            CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
            snapshot.workspace_revision,
            target=target,
            payload={"width": 1280},
        )
    )
    assert result.status is CommandResultStatus.REJECTED
    assert result.command_rejection is not None
    assert dict(result.command_rejection.details)["reason"] == "payload_invalid"
    assert calls == []


def test_program_settings_apply_state_joins_text_ime_modal_export_and_ab(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "a.movix", "A")
    a = workspace.observe().tabs[0]
    _create(router, tmp_path / "b.movix", "B")
    b = workspace.observe().tabs[1]
    workspace.switch_current_tab(
        SwitchCurrentTabRequest(a.tab_id, workspace.observe().workspace_revision)
    )
    current = router.snapshot()
    assert current.current_target is not None
    router.update_interaction(
        target=current.current_target,
        focus_scope=FocusScope.TEXT_INPUT,
    )
    text = router.snapshot()
    assert text.state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS).enabled
    router.publish_export_observation(
        ExportCommandObservation(
            a.tab_id,
            a.session_id,
            a.runtime_id,
            a.runtime_generation,
            "export-a",
            True,
            None,
            None,
        )
    )
    assert router.snapshot().state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS).enabled
    target = router.snapshot().current_target
    router.update_interaction(target=target, ime_composing=True)
    assert (
        router.snapshot().state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS).reason_code
        is CommandReasonCode.IME_COMPOSING
    )
    target = router.snapshot().current_target
    router.update_interaction(target=target, ime_composing=False)
    router.update_application_interaction(modal_active=True)
    assert (
        router.snapshot().state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS).reason_code
        is CommandReasonCode.MODAL_ACTIVE
    )
    router.update_application_interaction(modal_active=False)
    b_snapshot = router.snapshot_for(
        tab_id=b.tab_id,
        session_id=b.session_id,
        runtime_id=b.runtime_id,
        runtime_generation=b.runtime_generation,
    )
    assert b_snapshot is not None
    assert b_snapshot.state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS).enabled


def test_program_settings_router_constructs_one_exact_request_and_maps_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "apply.movix", "Apply")
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    editing = session.editing
    execute = type(editing).execute
    requests = []

    def capture(self, request):
        requests.append(request)
        return execute(self, request)

    monkeypatch.setattr(type(editing), "execute", capture)

    def apply(settings: ProgramSettings):
        snapshot = router.snapshot()
        return router.dispatch(
            WorkspaceCommandInvocation(
                f"apply-{len(requests)}",
                CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
                snapshot.workspace_revision,
                target=snapshot.current_target,
                payload=settings,
            )
        )

    before = session.observe()
    no_op = apply(before.project.sequence.program_settings)
    assert no_op.status is CommandResultStatus.EXECUTED
    assert no_op.project_edit_result.status is ProjectEditStatus.NO_OP
    before_command = router.snapshot()
    before_tab = router.snapshot_for(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    committed = apply(_settings(1_280))
    assert committed.status is CommandResultStatus.EXECUTED
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert len(requests) == 2
    request = requests[-1]
    assert request.expected == before.editing.version
    assert request.operations == (
        ReplaceProgramSettingsEdit(program_settings=_settings(1_280)),
    )
    assert request.name == "Change Program Settings"
    assert request.impact_summary == ("program_settings",)
    assert request.origin is ProjectMutationOrigin.MANUAL
    assert request.transaction_id is None
    after = session.observe()
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.cursor == before.editing.history.cursor + 1
    after_command = router.snapshot()
    after_tab = router.snapshot_for(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    assert before_tab is not None and after_tab is not None
    assert after_command.workspace_revision == before_command.workspace_revision
    assert after_tab.tab_revision == before_tab.tab_revision + 1
    assert after_tab.session_revision == before_tab.session_revision + 1
    assert after_tab.project_revision == before_tab.project_revision + 1
    assert after_tab.runtime_revision == before_tab.runtime_revision
    assert after_tab.focus_epoch == before_tab.focus_epoch
    assert after_tab.selection_correlation == before_tab.selection_correlation
    assert after_tab.command_revision == before_tab.command_revision + 1
    assert after_command.command_revision == before_command.command_revision + 1


def test_program_settings_apply_rejected_is_executed_and_preserves_owner(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "rejected.movix")
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    before = session.observe()
    settings = ProgramSettings(
        FrameRate(30_000, 1_001),
        before.project.sequence.program_settings.canvas,
    )
    snapshot = router.snapshot()
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "apply-rejected",
            CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=settings,
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing.history == before.editing.history
    assert after.state.is_dirty == before.state.is_dirty
    assert after.state.project_revision == before.state.project_revision


@pytest.mark.parametrize("failure", (RuntimeError("boom"), object()))
def test_program_settings_owner_protocol_failure_is_fail_fast_and_called_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: object,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "protocol.movix", "Protocol")
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    calls = []

    def fail(_self, request):
        calls.append(request)
        if isinstance(failure, BaseException):
            raise failure
        return failure

    monkeypatch.setattr(type(session.editing), "execute", fail)
    snapshot = router.snapshot()
    invocation = WorkspaceCommandInvocation(
        "apply-protocol",
        CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
        snapshot.workspace_revision,
        target=snapshot.current_target,
        payload=_settings(1_280),
    )
    with pytest.raises((RuntimeError, TypeError)):
        router.dispatch(invocation)
    assert len(calls) == 1


def test_program_settings_forbidden_cancelled_owner_status_is_fail_fast(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "cancelled-status.movix", "Cancelled")
    snapshot = router.snapshot()
    target = snapshot.current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    calls = []

    def cancelled(_self, request):
        calls.append(request)
        return ProjectEditResult(
            ProjectEditStatus.CANCELLED,
            session.editing.observe(),
        )

    monkeypatch.setattr(type(session.editing), "execute", cancelled)
    with pytest.raises(RuntimeError, match="forbidden ProjectEditStatus"):
        router.dispatch(
            WorkspaceCommandInvocation(
                "apply-cancelled-status",
                CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
                snapshot.workspace_revision,
                target=target,
                payload=_settings(1_280),
            )
        )
    assert len(calls) == 1


def test_program_settings_commit_survives_post_commit_projection_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "observer.movix", "Observer")
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    snapshot = router.snapshot()
    fallback_target = router.snapshot_for(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    assert fallback_target is not None
    observations = []

    class _Observer:
        def _observe_workspace_projection_degraded(self, **kwargs) -> bool:
            observations.append(kwargs)
            return True

        def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_caught_exception(self, **_kwargs) -> bool:
            return True

    router._bind_local_diagnostics_observer(_Observer())
    projection_snapshot = router._projection.snapshot
    calls = 0

    def fail_after_b():
        nonlocal calls
        calls += 1
        if calls == 1:
            return projection_snapshot()
        raise RuntimeError("post-commit projection failed")

    monkeypatch.setattr(router._projection, "snapshot", fail_after_b)
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "apply-observer",
            CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
            snapshot.workspace_revision,
            target=target,
            payload=_settings(1_280),
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert result.workspace_snapshot == snapshot
    assert result.target_snapshot == fallback_target
    assert session.observe().project.sequence.program_settings == _settings(1_280)
    assert len(observations) == 1
    observation = observations[0]
    version = result.project_edit_result.observation.version
    assert observation == {
        "source": "workspace",
        "category": "workspace_projection_degraded",
        "code": "program_settings_projection_refresh_failed",
        "phase": "program_settings_projection_refresh",
        "lifecycle": "committed",
        "origin": "workspace_command_router",
        "operation_id": "apply-observer",
        "workspace_id": snapshot.workspace_id,
        "workspace_revision": snapshot.workspace_revision,
        "command": "edit.apply_program_settings",
        "tab_id": fallback_target.tab_id,
        "session_id": fallback_target.session_id,
        "runtime_id": fallback_target.runtime_id,
        "runtime_generation": fallback_target.runtime_generation,
        "project_id": version.project_id,
        "project_revision": version.project_revision,
        "command_revision": fallback_target.command_revision,
        "exception": observation["exception"],
    }
    assert isinstance(observation["exception"], RuntimeError)


def test_program_settings_projection_failure_without_observer_is_silent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "silent-observer.movix", "Silent")
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    projection_snapshot = router._projection.snapshot
    calls = 0

    def fail_after_b():
        nonlocal calls
        calls += 1
        if calls == 1:
            return projection_snapshot()
        raise RuntimeError("RAW_REFRESH_MESSAGE")

    monkeypatch.setattr(router._projection, "snapshot", fail_after_b)
    with caplog.at_level("DEBUG"):
        result = router.dispatch(
            WorkspaceCommandInvocation(
                "apply-silent-observer",
                CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
                snapshot.workspace_revision,
                target=target,
                payload=_settings(1_280),
            )
        )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert caplog.records == []
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_workspace_diagnostics_emit_typed_owner_failure_but_not_command_rejection() -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    operation_observations = []

    class _Observer:
        def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_operation_failure(self, **kwargs) -> bool:
            operation_observations.append(kwargs)
            return True

        def _observe_workspace_caught_exception(self, **_kwargs) -> bool:
            raise AssertionError("caught exception family must stay separate")

    router._bind_local_diagnostics_observer(_Observer())
    snapshot = router.snapshot()
    origin = WorkspaceCommandOrigin(
        "open-owner-failure",
        snapshot.workspace_id,
        CommandId.DOCUMENT_OPEN,
        WorkspaceCommandScope.APPLICATION_GLOBAL,
        snapshot.workspace_revision,
        None,
        "document.open",
    )
    lifecycle = WorkspaceLifecycleResult(
        WorkspaceLifecycleResultStatus.REJECTED,
        "operation-open-failure",
        workspace.observe(),
        error=WorkspaceOperationError(
            WorkspaceOperationErrorCode.PATH_INVALID,
            "RAW_OWNER_FAILURE_MESSAGE",
            WorkspaceOperationPhase.LOADING,
            snapshot.workspace_id,
            operation_id="operation-open-failure",
        ),
    )

    router._observe_workspace_operation_failure(origin, lifecycle)
    rejected = router.dispatch(
        WorkspaceCommandInvocation(
            "stale-open-rejection",
            CommandId.DOCUMENT_OPEN,
            snapshot.workspace_revision + 1,
        )
    )

    assert rejected.status is CommandResultStatus.COMMAND_STATE_STALE
    assert len(operation_observations) == 1
    observation = operation_observations[0]
    assert observation["category"] == "workspace_operation_failure"
    assert observation["owner"] == "workspace"
    assert observation["code"] == "workspace_path_invalid"
    assert observation["reason"] == "-"
    assert observation["phase"] == "loading"
    assert observation["command"] == "document.open"
    assert "exception" not in observation
    assert "RAW_OWNER_FAILURE_MESSAGE" not in repr(observation)


def test_workspace_diagnostics_preserve_safe_path_identity_reason() -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    observations = []

    class _Observer:
        def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_operation_failure(self, **kwargs) -> bool:
            observations.append(kwargs)
            return True

        def _observe_workspace_caught_exception(self, **_kwargs) -> bool:
            return True

    router._bind_local_diagnostics_observer(_Observer())
    snapshot = router.snapshot()
    origin = WorkspaceCommandOrigin(
        "open-identity-failure",
        snapshot.workspace_id,
        CommandId.DOCUMENT_OPEN,
        WorkspaceCommandScope.APPLICATION_GLOBAL,
        snapshot.workspace_revision,
        None,
        "document.open",
    )
    lifecycle = WorkspaceLifecycleResult(
        WorkspaceLifecycleResultStatus.REJECTED,
        "operation-open-identity-failure",
        workspace.observe(),
        error=WorkspaceOperationError(
            WorkspaceOperationErrorCode.PATH_IDENTITY_UNAVAILABLE,
            "RAW_IDENTITY_MESSAGE",
            WorkspaceOperationPhase.PREPARING,
            snapshot.workspace_id,
            operation_id="operation-open-identity-failure",
            cause_code="directory_case_rule_unavailable",
        ),
    )

    router._observe_workspace_operation_failure(origin, lifecycle)

    assert len(observations) == 1
    assert observations[0]["reason"] == "directory_case_rule_unavailable"
    assert "RAW_IDENTITY_MESSAGE" not in repr(observations[0])


def test_workspace_continuation_exception_is_quarantined_and_stable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    caught_observations = []

    class _Observer:
        def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
            raise AssertionError("continuation exception must not be an operation failure")

        def _observe_workspace_caught_exception(self, **kwargs) -> bool:
            caught_observations.append(kwargs)
            return True

    router._bind_local_diagnostics_observer(_Observer())
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "new-continuation-failure",
            CommandId.DOCUMENT_NEW,
            router.snapshot().workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED

    def fail_resume(*_args) -> None:
        raise RuntimeError("RAW_CONTINUATION_MESSAGE")

    monkeypatch.setattr(router, "_resume_target_dialog", fail_resume)
    result = router.continue_pending(
        continuation=initial.continuation,
        payload=NewWorkspaceProjectRequest(
            "Quarantined",
            "Quarantined Sequence",
            "Quarantined Timeline",
            (tmp_path / "quarantined.movix").resolve(),
            False,
            _settings(),
            initial.origin.captured_workspace_revision,
        ),
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.owner_error is not None
    assert result.owner_error.code == "workspace_continuation_dispatch_failed"
    assert result.owner_error.message == "Workspace continuation dispatch failed"
    assert "RAW_CONTINUATION_MESSAGE" not in result.owner_error.message
    assert router._continuations[initial.continuation.token].state.value == "quarantined"
    assert len(caught_observations) == 1
    observation = caught_observations[0]
    assert observation["category"] == "workspace_caught_exception"
    assert observation["code"] == "workspace_continuation_dispatch_failed"
    assert observation["phase"] == "continuation_dispatch"
    assert observation["lifecycle"] == "quarantined"
    assert observation["continuation_id"] == initial.continuation.token
    assert isinstance(observation["exception"], RuntimeError)

    replay = router.continue_pending(
        continuation=initial.continuation,
        payload=NewWorkspaceProjectRequest(
            "Quarantined",
            "Quarantined Sequence",
            "Quarantined Timeline",
            (tmp_path / "quarantined.movix").resolve(),
            False,
            _settings(),
            initial.origin.captured_workspace_revision,
        ),
    )
    assert replay.continuation_rejection is not None
    assert replay.continuation_rejection.code is WorkspaceContinuationRejectionCode.CONSUMED
    assert len(caught_observations) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_program_settings_noop_preserves_redo_branch(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "redo.movix", "Redo")

    def dispatch(command_id: CommandId, payload=None):
        snapshot = router.snapshot()
        return router.dispatch(
            WorkspaceCommandInvocation(
                f"{command_id.value}-{snapshot.current_target.expected_project_revision}",
                command_id,
                snapshot.workspace_revision,
                target=snapshot.current_target,
                payload=payload,
            )
        )

    committed = dispatch(CommandId.EDIT_APPLY_PROGRAM_SETTINGS, _settings(1_280))
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    undone = dispatch(CommandId.EDIT_UNDO)
    assert undone.project_edit_result.status is ProjectEditStatus.COMMITTED
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    before_noop = session.observe()
    assert before_noop.editing.history.can_redo
    no_op = dispatch(
        CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
        before_noop.project.sequence.program_settings,
    )
    assert no_op.project_edit_result.status is ProjectEditStatus.NO_OP
    after_noop = session.observe()
    assert after_noop.editing.history == before_noop.editing.history
    assert after_noop.state.project_revision == before_noop.state.project_revision
    redone = dispatch(CommandId.EDIT_REDO)
    assert redone.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.sequence.program_settings == _settings(1_280)


def test_program_settings_delayed_a_apply_does_not_redirect_to_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "a-stale.movix", "A")
    a = workspace.observe().tabs[0]
    _create(router, tmp_path / "b-stale.movix", "B")
    b = workspace.observe().tabs[1]
    workspace.switch_current_tab(
        SwitchCurrentTabRequest(a.tab_id, workspace.observe().workspace_revision)
    )
    a_target = router.snapshot().current_target
    a_session = workspace.get_project_session(tab_id=a.tab_id, session_id=a.session_id)
    b_session = workspace.get_project_session(tab_id=b.tab_id, session_id=b.session_id)
    a_before = a_session.observe().semantic_snapshot
    b_before = b_session.observe().semantic_snapshot
    calls = []
    execute = type(a_session.editing).execute

    def capture(self, request):
        calls.append((self.session_id, request))
        return execute(self, request)

    monkeypatch.setattr(type(a_session.editing), "execute", capture)
    workspace.switch_current_tab(
        SwitchCurrentTabRequest(b.tab_id, workspace.observe().workspace_revision)
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "delayed-a-program-settings",
            CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
            router.snapshot().workspace_revision,
            target=a_target,
            payload=_settings(1_280),
        )
    )
    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert calls == []
    assert a_session.observe().semantic_snapshot == a_before
    assert b_session.observe().semantic_snapshot == b_before


@pytest.mark.parametrize(
    "settings",
    (
        ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_280, 1_080, Fraction(1, 1)),
        ),
        ProgramSettings(
            FrameRate(24, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        ProgramSettings(
            FrameRate(24, 1),
            ProgramCanvas(1_280, 720, Fraction(4, 3)),
        ),
    ),
)
def test_canvas_rate_and_combined_apply_each_create_at_most_one_entry(
    tmp_path: Path,
    settings: ProgramSettings,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / f"single-{settings.canvas.width_pixels}-{settings.edit_rate.numerator}.movix", "Single")
    snapshot = router.snapshot()
    target = snapshot.current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    before = session.observe()
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "single-program-settings",
            CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
            snapshot.workspace_revision,
            target=target,
            payload=settings,
        )
    )
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    assert after.editing.history.cursor == before.editing.history.cursor + 1
    assert after.state.project_revision == before.state.project_revision + 1


def test_pending_dto_supports_lifecycle_and_domain_owned_closed_branches(
    tmp_path: Path,
) -> None:
    lifecycle = WorkspaceCommandPending(
        WorkspaceCommandPendingKind.LIFECYCLE_DECISION,
        operation_id="operation",
    )
    child = WorkspaceCommandPending(
        WorkspaceCommandPendingKind.LIFECYCLE_CHILD_TERMINAL,
        operation_id="operation",
    )
    domain = WorkspaceCommandPending(
        WorkspaceCommandPendingKind.EXPORT_JOB,
        job_id="job",
    )
    assert lifecycle.operation_id == child.operation_id == "operation"
    assert domain.job_id == "job"
    with pytest.raises(ValueError):
        WorkspaceCommandPending(
            WorkspaceCommandPendingKind.EXPORT_JOB,
            operation_id="operation",
            job_id="job",
        )

    router = WorkspaceCommandRouter(Workspace())
    _create(router, tmp_path / "pending.movix", "Pending")
    snapshot = router.snapshot()
    origin = WorkspaceCommandOrigin(
        "export-job",
        snapshot.workspace_id,
        CommandId.EXPORT_START,
        WorkspaceCommandScope.CURRENT_TAB,
        snapshot.workspace_revision,
        snapshot.current_target,
        "export.start.target",
    )
    result = WorkspaceCommandResult(
        CommandResultStatus.PENDING,
        CommandId.EXPORT_START,
        origin,
        snapshot,
        target_snapshot=router.snapshot_for(
            tab_id=origin.target.tab_id,
            session_id=origin.target.session_id,
            runtime_id=origin.target.runtime_id,
            runtime_generation=origin.target.runtime_generation,
        ),
        pending=domain,
    )
    assert result.lifecycle_result is None
    assert result.continuation is None
    with pytest.raises(ValueError):
        WorkspaceCommandResult(
            CommandResultStatus.PENDING,
            CommandId.EXPORT_START,
            origin,
            snapshot,
            pending=lifecycle,
        )


@pytest.mark.parametrize(
    ("factory", "error"),
    (
        (lambda: SelectionSummary("selection", ("a", "a"), "a"), ValueError),
        (lambda: SelectionSummary("selection", ("a",), None), ValueError),
        (lambda: SelectionSummary("selection", (), "a"), ValueError),
    ),
)
def test_selection_summary_closed_validation(factory, error) -> None:
    with pytest.raises(error):
        factory()


def test_workspace_snapshot_covers_every_command_state_per_scope(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    empty = router.snapshot()
    assert len(empty.states) == 128
    assert empty.current_target is None
    assert empty.state_for(CommandId.EDIT_DELETE).reason_code is CommandReasonCode.CURRENT_TAB_REQUIRED

    created = _create(router, tmp_path / "one.movix", "One")
    assert created.status is CommandResultStatus.EXECUTED
    current = router.snapshot()
    target = current.current_target
    assert target is not None
    tab = router.snapshot_for(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    assert tab is not None
    assert len(tab.states) == 118
    assert current.current_target == _target(tab)
    with pytest.raises(ValueError):
        tab.state_for(CommandId.DOCUMENT_NEW)


def test_product_dispatch_has_no_owner_not_connected_fallback() -> None:
    source = Path(command_module.__file__).read_text(encoding="utf-8")
    assert "owner_not_connected" not in source


def test_saving_join_blocks_only_a_persistent_families(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app.project_storage_fakes import (
        _FakePreparedProjectPublicationStorage,
    )

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "a.movix", "A")
    a = workspace.observe().tabs[0]
    _create(router, tmp_path / "b.movix", "B")
    b = workspace.observe().tabs[1]
    for tab, width in ((a, 1_280), (b, 1_024)):
        session = workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        observed = session.editing.observe()
        edited = session.editing.execute(
            ProjectEditRequest(
                expected=observed.version,
                operations=(ReplaceProgramSettingsEdit(_settings(width)),),
                name="Dirty project",
            )
        )
        assert edited.status.value == "committed"
    switched = workspace.switch_current_tab(
        SwitchCurrentTabRequest(a.tab_id, workspace.observe().workspace_revision)
    )
    assert switched.status.value == "committed"
    current = router.snapshot()
    router.update_interaction(
        target=current.current_target,
        focus_scope=FocusScope.PREVIEW,
    )
    current = router.snapshot()
    router.publish_export_observation(
        ExportCommandObservation(
            a.tab_id,
            a.session_id,
            a.runtime_id,
            a.runtime_generation,
            "active-export",
            True,
            None,
            None,
        )
    )
    current = router.snapshot()
    a_target = current.current_target
    b_before = router.snapshot_for(
        tab_id=b.tab_id,
        session_id=b.session_id,
        runtime_id=b.runtime_id,
        runtime_generation=b.runtime_generation,
    )
    assert a_target is not None and b_before is not None
    entered = Event()
    release = Event()
    publish = storage.publish_prepared

    def blocking_publish(plan):
        entered.set()
        assert release.wait(5)
        return publish(plan)

    monkeypatch.setattr(storage, "publish_prepared", blocking_publish)
    results = []

    def save_a() -> None:
        results.append(
            router.dispatch(
                WorkspaceCommandInvocation(
                    "save-a",
                    CommandId.DOCUMENT_SAVE,
                    current.workspace_revision,
                    target=a_target,
                    payload=SaveWorkspaceProjectRequest(
                        a_target.tab_id,
                        a_target.session_id,
                        a_target.expected_tab_revision,
                        a_target.expected_session_revision,
                        a_target.expected_project_revision,
                    ),
                )
            )
        )

    worker = Thread(target=save_a)
    worker.start()
    if not entered.wait(5):
        worker.join(1)
        raise AssertionError(f"save did not reach publication: {results!r}")
    try:
        saving = router.snapshot()
        for command_id in (
            CommandId.DOCUMENT_SAVE,
            CommandId.DOCUMENT_SAVE_AS,
            CommandId.DOCUMENT_CLOSE,
            CommandId.MEDIA_IMPORT,
            CommandId.EDIT_UNDO,
            CommandId.EDIT_REDO,
            CommandId.EDIT_DELETE,
            CommandId.EDIT_SPLIT,
            CommandId.EDIT_RENAME_TRACK,
            CommandId.EDIT_REORDER_TRACK,
            CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
            CommandId.EXPORT_START,
            CommandId.EXPORT_RETRY,
        ):
            assert (
                saving.state_for(command_id).reason_code
                is CommandReasonCode.TARGET_SAVING
            )
        assert (
            saving.state_for(CommandId.PLAYBACK_TOGGLE).reason_code
            is CommandReasonCode.PREVIEW_UNAVAILABLE
        )
        assert saving.state_for(CommandId.EXPORT_CANCEL).enabled
        assert saving.state_for(CommandId.DOCUMENT_NEW).enabled
        assert saving.state_for(CommandId.DOCUMENT_OPEN).enabled
        b_during = router.snapshot_for(
            tab_id=b.tab_id,
            session_id=b.session_id,
            runtime_id=b.runtime_id,
            runtime_generation=b.runtime_generation,
        )
        assert b_during is not None
        assert b_during.command_revision == b_before.command_revision
        assert b_during.state_for(CommandId.DOCUMENT_SAVE).enabled
    finally:
        release.set()
    worker.join(5)
    assert not worker.is_alive()
    assert results[0].status is CommandResultStatus.EXECUTED


def test_target_dialog_cancel_and_wrong_dialog_are_exact_and_single_use() -> None:
    router = WorkspaceCommandRouter(Workspace())
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation("new-dialog", CommandId.DOCUMENT_NEW, before.workspace_revision)
    )
    wrong = router.continue_pending(
        continuation=initial.continuation,
        payload=CommandDialogCancelledPayload(
            "wrong-dialog",
            initial.dialog_request.dialog_kind,
        ),
    )
    assert wrong.status is CommandResultStatus.REJECTED
    assert wrong.continuation_rejection.code is WorkspaceContinuationRejectionCode.MISMATCH
    cancelled = router.continue_pending(
        continuation=initial.continuation,
        payload=CommandDialogCancelledPayload(
            initial.dialog_request.dialog_id,
            initial.dialog_request.dialog_kind,
        ),
    )
    assert cancelled.status is CommandResultStatus.DIALOG_CANCELLED
    replay = router.continue_pending(
        continuation=initial.continuation,
        payload=CommandDialogCancelledPayload(
            initial.dialog_request.dialog_id,
            initial.dialog_request.dialog_kind,
        ),
    )
    assert replay.continuation_rejection.code is WorkspaceContinuationRejectionCode.CONSUMED


def test_exit_preparing_and_closed_are_projected_without_second_dispatch(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "dirty-exit.movix", "Dirty Exit")
    session = workspace.get_project_session(
        tab_id=workspace.observe().tabs[0].tab_id,
        session_id=workspace.observe().tabs[0].session_id,
    )
    observed = session.editing.observe()
    session.editing.execute(
        ProjectEditRequest(
            expected=observed.version,
            operations=(ReplaceProgramSettingsEdit(_settings(1_280)),),
            name="Dirty for Exit",
        )
    )
    before = router.snapshot()
    pending = router.dispatch(
        WorkspaceCommandInvocation(
            "exit-dirty",
            CommandId.APPLICATION_EXIT,
            before.workspace_revision,
            payload=ExitWorkspaceRequest(before.workspace_revision),
        )
    )
    assert pending.status is CommandResultStatus.PENDING
    assert (
        pending.pending.kind
        is WorkspaceCommandPendingKind.LIFECYCLE_DECISION
    )
    preparing = router.snapshot()
    for command_id in (
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_SAVE,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.APPLICATION_EXIT,
    ):
        assert (
            preparing.state_for(command_id).reason_code
            is CommandReasonCode.WORKSPACE_EXIT_PREPARING
        )
    returned = router.continue_pending(
        continuation=pending.continuation,
        payload=ContinueWorkspaceLifecycleRequest(
            pending.lifecycle_result.continuation,
            cancel=True,
        ),
    )
    assert returned.status is CommandResultStatus.DIALOG_CANCELLED

    empty_router = WorkspaceCommandRouter(Workspace())
    empty = empty_router.snapshot()
    invocation = WorkspaceCommandInvocation(
        "exit-empty",
        CommandId.APPLICATION_EXIT,
        empty.workspace_revision,
        payload=ExitWorkspaceRequest(empty.workspace_revision),
    )
    first = empty_router.dispatch(invocation)
    replay = empty_router.dispatch(invocation)
    assert first.status is replay.status is CommandResultStatus.EFFECT_REQUIRED
    assert first.shell_effect == replay.shell_effect
    assert all(
        state.reason_code is CommandReasonCode.WORKSPACE_CLOSED
        for state in first.workspace_snapshot.states
        if state.visible
    )


def test_background_tab_changes_do_not_stale_current_projection(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "a.movix", "A")
    _create(router, tmp_path / "b.movix", "B")
    a, b = workspace.observe().tabs
    switched = workspace.switch_current_tab(
        SwitchCurrentTabRequest(a.tab_id, workspace.observe().workspace_revision)
    )
    assert switched.status.value == "committed"
    current_before = router.snapshot()
    b_snapshot = router.snapshot_for(
        tab_id=b.tab_id,
        session_id=b.session_id,
        runtime_id=b.runtime_id,
        runtime_generation=b.runtime_generation,
    )
    router.update_interaction(
        target=_target(b_snapshot),
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=("clip-b",),
        primary_clip_id="clip-b",
    )
    current_after = router.snapshot()
    assert current_after.current_target.tab_id == a.tab_id
    assert current_after.command_revision == current_before.command_revision
    assert current_after.current_target == current_before.current_target


def test_delayed_exact_undo_stays_on_a_and_stale_origin_is_zero_effect(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "a.movix", "A")
    _create(router, tmp_path / "b.movix", "B")
    a, b = workspace.observe().tabs
    session_a = workspace.get_project_session(tab_id=a.tab_id, session_id=a.session_id)
    observed = session_a.editing.observe()
    session_a.editing.execute(
        ProjectEditRequest(
            expected=observed.version,
            operations=(ReplaceProgramSettingsEdit(_settings(1_280)),),
            name="Canvas",
        )
    )
    a_snapshot = router.snapshot_for(
        tab_id=a.tab_id,
        session_id=a.session_id,
        runtime_id=a.runtime_id,
        runtime_generation=a.runtime_generation,
    )
    captured = WorkspaceCommandInvocation(
        "undo-a",
        CommandId.EDIT_UNDO,
        workspace.observe().workspace_revision,
        target=_target(a_snapshot),
    )
    result = router.dispatch(captured)
    assert result.status is CommandResultStatus.EXECUTED
    assert result.origin.target.tab_id == a.tab_id
    assert workspace.observe().current_tab_id == b.tab_id

    fresh = session_a.editing.observe()
    session_a.editing.execute(
        ProjectEditRequest(
            expected=fresh.version,
            operations=(ReplaceProgramSettingsEdit(_settings(1_024)),),
            name="Canvas again",
        )
    )
    stale_target = _target(router.snapshot_for(
        tab_id=a.tab_id,
        session_id=a.session_id,
        runtime_id=a.runtime_id,
        runtime_generation=a.runtime_generation,
    ))
    fresh = session_a.editing.observe()
    session_a.editing.execute(
        ProjectEditRequest(
            expected=fresh.version,
            operations=(ReplaceProgramSettingsEdit(_settings(960)),),
            name="Invalidate",
        )
    )
    before = session_a.observe()
    stale = router.dispatch(
        WorkspaceCommandInvocation(
            "stale-undo",
            CommandId.EDIT_UNDO,
            workspace.observe().workspace_revision,
            target=stale_target,
        )
    )
    after = session_a.observe()
    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert before.state.project_revision == after.state.project_revision
    assert before.editing.history == after.editing.history


def test_focus_selection_drag_and_effect_projection_share_one_snapshot(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "focus.movix", "Focus")
    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=("clip",),
        primary_clip_id="clip",
    )
    timeline = router.snapshot()
    assert timeline.state_for(CommandId.EDIT_DELETE).enabled
    first_correlation = timeline.current_target.selection_correlation
    router.update_interaction(
        target=timeline.current_target,
        timeline_drag_active=True,
    )
    dragging = router.snapshot()
    assert dragging.state_for(CommandId.EDIT_DELETE).reason_code is CommandReasonCode.TIMELINE_DRAG_ACTIVE
    router.update_interaction(
        target=dragging.current_target,
        timeline_drag_active=False,
        focus_scope=FocusScope.TEXT_INPUT,
    )
    text = router.snapshot()
    assert text.state_for(CommandId.EDIT_DELETE).reason_code is CommandReasonCode.TEXT_INPUT_ACTIVE
    assert text.current_target.selection_correlation == first_correlation

@pytest.mark.parametrize("command_id", (CommandId.EDIT_DELETE, CommandId.EDIT_SPLIT))
def test_delete_and_split_use_fresh_router_selection_as_one_transaction(
    tmp_path: Path, command_id: CommandId
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / f"{command_id.name}.movix")
    initial = router.snapshot()
    router.update_interaction(
        target=initial.current_target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=("clip-v1-001",),
        primary_clip_id="clip-v1-001",
    )
    selected = router.snapshot()
    if command_id is CommandId.EDIT_SPLIT:
        assert (
            selected.state_for(command_id).reason_code
            is CommandReasonCode.NO_SELECTION
        )
        router.update_interaction(
            target=selected.current_target,
            playhead=Time.seconds(1),
        )
        ready = router.snapshot()
    else:
        ready = selected
    assert ready.state_for(command_id).enabled
    before = workspace.get_project_session(
        tab_id=ready.current_target.tab_id,
        session_id=ready.current_target.session_id,
    ).observe()
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"{command_id.value}-once",
            command_id,
            ready.workspace_revision,
            target=ready.current_target,
        )
    )
    after = workspace.get_project_session(
        tab_id=ready.current_target.tab_id,
        session_id=ready.current_target.session_id,
    ).observe()
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status.value == "committed"
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.cursor == before.editing.history.cursor + 1


def test_unobservable_payload_keeps_requested_path_without_resolving(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = (tmp_path / "unobservable-payload.mp4").resolve()
    real_resolve = Path.resolve
    calls: list[Path] = []

    def failing_resolve(self: Path, *args: object, **kwargs: object):
        if self == target:
            calls.append(self)
            raise PermissionError("denied")
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", failing_resolve)

    payload = ExportStartCommandPayload(unobservable_path=target)

    assert payload.observation is None
    assert payload.unobservable_path == target
    assert payload.target == target
    assert payload.replace_existing is False
    assert calls == []


def test_unobservable_payload_shape_validation_never_resolves(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = (tmp_path / "shape.mp4").resolve()

    def forbidden_resolve(self: Path, *args: object, **kwargs: object):
        raise AssertionError(
            "unobservable payload must not call Path.resolve"
        )

    def forbidden_stat(self: Path, *args: object, **kwargs: object):
        raise AssertionError(
            "unobservable payload must not call Path.stat"
        )

    monkeypatch.setattr(Path, "resolve", forbidden_resolve)
    monkeypatch.setattr(Path, "stat", forbidden_stat)

    payload = ExportStartCommandPayload(unobservable_path=target)
    assert payload.target == target
    assert payload.unobservable_path == target

    with pytest.raises(ValueError):
        ExportStartCommandPayload(unobservable_path=Path("relative.mp4"))
    with pytest.raises(ValueError):
        ExportStartCommandPayload(
            unobservable_path=(target.parent / ".." / target.name)
        )
    with pytest.raises(ValueError):
        ExportStartCommandPayload(unobservable_path=target.with_suffix(".mov"))


def test_observation_payload_still_requires_canonical_path(
    tmp_path: Path,
) -> None:
    target = (tmp_path / "observed.mp4").resolve()
    observation = observe_local_file(target)
    payload = ExportStartCommandPayload(observation)
    assert payload.target == Path(observation.canonical_path)

    non_canonical = LocalFileObservation(
        str(target.parent / "sub" / ".." / target.name),
        LocalFileType.MISSING,
    )
    assert non_canonical.canonical_path != str(target.resolve())
    with pytest.raises(ValueError):
        ExportStartCommandPayload(non_canonical)


def test_tab_target_and_projection_shares_one_coherent_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One live tab's target and projection come from a single read.

    The command target is a field of the projected snapshot, so a caller that
    needs both used to read the coherent workspace twice for the same instant.
    The Program playhead path needs it once per accepted frame, where that
    duplicate read is the largest GUI cost; the paired entry point must return
    exactly the target the projection names and read it only once.
    """

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "paired.movix")
    snapshot = router.snapshot()
    target = snapshot.current_target
    projection_owner = router._projection
    reads: list[int] = []
    original = type(projection_owner)._coherent_workspace

    def counted(self):
        result = original(self)
        reads.append(1)
        return result

    monkeypatch.setattr(
        type(projection_owner), "_coherent_workspace", counted
    )
    paired = projection_owner.tab_target_and_projection(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    assert len(reads) == 1
    assert paired is not None
    paired_target, paired_projection = paired
    assert paired_projection.snapshot.tab_id == paired_target.tab_id
    assert (
        paired_projection.snapshot.tab_revision
        == paired_target.expected_tab_revision
    )
    assert (
        paired_projection.snapshot.command_revision
        == paired_target.expected_command_revision
    )
    assert paired_projection.playhead == Time.zero()
    # A tab that is not the requested identity returns nothing at all instead
    # of a target the caller could act on.
    assert (
        projection_owner.tab_target_and_projection(
            tab_id=target.tab_id,
            session_id="session-not-live",
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        is None
    )
    assert len(reads) == 2


def test_playhead_update_refreshes_only_the_updated_tab_before_mutating(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A playhead-only interaction update keeps the live-tab invariants.

    It must still drop retired tabs, create a missing interaction record and
    reject a stale session identity, but it must not evaluate the whole
    command matrix for every tab: that work belongs to a projection read,
    which still happens on its own path and still sees the updated playhead.
    """

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "playhead.movix")
    snapshot = router.snapshot()
    target = snapshot.current_target
    projection_owner = router._projection
    published: list[int] = []
    original_publish = type(projection_owner)._publish_tab

    def counted_publish(self, *args, **kwargs):
        published.append(1)
        return original_publish(self, *args, **kwargs)

    monkeypatch.setattr(
        type(projection_owner), "_publish_tab", counted_publish
    )
    router.update_interaction(target=target, playhead=Time.seconds(3))
    assert published == []
    fresh = router.snapshot()
    assert fresh.current_target.expected_runtime_revision > (
        target.expected_runtime_revision
    )
    assert fresh.current_target.tab_id == target.tab_id
    # The projection path still publishes and still names the new playhead.
    projection = router._projection.tab_projection(fresh.current_target)
    assert projection is not None
    assert projection.playhead == Time.seconds(3)
    assert published
    # A stale identity is still rejected before any mutation happens.
    with pytest.raises(ValueError):
        router.update_interaction(
            target=_stale_target(fresh.current_target),
            playhead=Time.seconds(4),
        )


def _stale_target(target) -> WorkspaceCommandTarget:
    return WorkspaceCommandTarget(
        target.tab_id,
        target.session_id,
        target.runtime_id,
        target.runtime_generation,
        target.expected_tab_revision,
        target.expected_session_revision,
        target.expected_project_revision,
        target.expected_runtime_revision,
        target.expected_command_revision,
        target.focus_scope,
        target.focus_epoch,
        target.selection_correlation + "-stale",
    )


def test_advance_playhead_reads_the_workspace_once_per_position(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One accepted Program position costs one coherent read and one publish.

    The playhead path used to read a projection to compare the position, update
    the interaction and read another projection. Both reads evaluated the whole
    command matrix and observed every tab's Project, and the first result was
    thrown away. The single entry point must advance the position from the
    owner's own interaction record, publish exactly one projection for the new
    position, advance nothing when the position repeats, and publish nothing at
    all for a tab that is no longer live.
    """

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "advance.movix")
    target = router.snapshot().current_target
    owner = router._projection
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    reads: list[int] = []
    publishes: list[int] = []
    observations: list[int] = []
    revisions: list[int] = []
    original_read = type(owner)._coherent_workspace
    original_publish = type(owner)._publish_tab
    original_observe = type(session).observe
    original_advance = Workspace._advance_runtime_revision

    def counted_read(self):
        reads.append(1)
        return original_read(self)

    def counted_publish(self, *args, **kwargs):
        publishes.append(1)
        return original_publish(self, *args, **kwargs)

    def counted_observe(self):
        observations.append(1)
        return original_observe(self)

    def counted_advance(self, **kwargs):
        revisions.append(1)
        return original_advance(self, **kwargs)

    monkeypatch.setattr(type(owner), "_coherent_workspace", counted_read)
    monkeypatch.setattr(type(owner), "_publish_tab", counted_publish)
    monkeypatch.setattr(type(session), "observe", counted_observe)
    monkeypatch.setattr(Workspace, "_advance_runtime_revision", counted_advance)

    accepted = owner.advance_playhead_and_projection(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
        playhead=Time.seconds(3),
    )
    assert accepted is not None
    position_target, projection, advanced = accepted
    assert advanced is True
    assert (len(reads), len(publishes), len(observations), len(revisions)) == (
        1,
        1,
        1,
        1,
    )
    assert projection.playhead == Time.seconds(3)
    # The returned target and projection describe the same publication.
    assert projection.snapshot.tab_id == position_target.tab_id
    assert projection.snapshot.runtime_revision == (
        position_target.expected_runtime_revision
    )
    assert projection.snapshot.command_revision == (
        position_target.expected_command_revision
    )
    # The Project carried inside the projection is the revision the projection
    # names, which is what lets its other consumers (Timeline envelope, canvas
    # selection, Clip overlay) read one snapshot instead of one each.
    assert projection.session.state.project_revision == (
        projection.snapshot.project_revision
    )
    assert projection.session.editing.version.project_revision == (
        projection.snapshot.project_revision
    )
    first_command_revision = projection.snapshot.command_revision

    # The same position again advances nothing and publishes no new state.
    repeated = owner.advance_playhead_and_projection(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
        playhead=Time.seconds(3),
    )
    assert repeated is not None
    _, repeated_projection, repeated_advanced = repeated
    assert repeated_advanced is False
    assert (len(reads), len(publishes), len(observations), len(revisions)) == (
        2,
        2,
        2,
        1,
    )
    assert repeated_projection.snapshot.command_revision == first_command_revision
    assert repeated_projection.playhead == Time.seconds(3)

    # A retried position still advances the interaction revision by one.
    moved = owner.advance_playhead_and_projection(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
        playhead=Time.seconds(4),
    )
    assert moved is not None
    moved_target, moved_projection, moved_advanced = moved
    assert moved_advanced is True
    assert len(revisions) == 2
    assert moved_projection.playhead == Time.seconds(4)
    assert moved_target.expected_runtime_revision > (
        position_target.expected_runtime_revision
    )

    # A retired identity returns nothing and reads no Project at all.
    assert (
        owner.advance_playhead_and_projection(
            tab_id=target.tab_id,
            session_id="session-not-live",
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
            playhead=Time.seconds(5),
        )
        is None
    )
    assert (len(reads), len(observations), len(revisions)) == (3, 3, 2)
    with pytest.raises(TypeError):
        owner.advance_playhead_and_projection(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
            playhead=0,  # type: ignore[arg-type]
        )


def test_advance_playhead_projection_follows_edits_undo_and_redo(
    tmp_path: Path,
) -> None:
    """A reused projection is never a stale one: edits invalidate it.

    The position and the Project are independent inputs of the command
    projection. Advancing to an unchanged position after an edit, an Undo or a
    Redo must still return the current Project and a projection published from
    that revision, while reporting that the position itself did not advance.
    """

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "freshness.movix")
    target = router.snapshot().current_target
    owner = router._projection

    def advance(playhead: Time):
        return owner.advance_playhead_and_projection(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
            playhead=playhead,
        )

    def dispatch(command_id: CommandId, payload=None):
        snapshot = router.snapshot()
        return router.dispatch(
            WorkspaceCommandInvocation(
                f"{command_id.value}-{snapshot.current_target.expected_project_revision}",
                command_id,
                snapshot.workspace_revision,
                target=snapshot.current_target,
                payload=payload,
            )
        )

    initial = advance(Time.seconds(1))
    assert initial is not None
    _, initial_projection, initial_advanced = initial
    assert initial_advanced is True
    original_settings = initial_projection.session.project.sequence.program_settings

    committed = dispatch(CommandId.EDIT_APPLY_PROGRAM_SETTINGS, _settings(1_280))
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    after_edit = advance(Time.seconds(1))
    assert after_edit is not None
    _, edited_projection, edited_advanced = after_edit
    assert edited_advanced is False
    assert edited_projection.session.project.sequence.program_settings == _settings(
        1_280
    )
    assert edited_projection.snapshot.project_revision > (
        initial_projection.snapshot.project_revision
    )
    assert edited_projection.session.state.project_revision == (
        edited_projection.snapshot.project_revision
    )

    undone = dispatch(CommandId.EDIT_UNDO)
    assert undone.project_edit_result.status is ProjectEditStatus.COMMITTED
    after_undo = advance(Time.seconds(2))
    assert after_undo is not None
    _, undone_projection, undone_advanced = after_undo
    assert undone_advanced is True
    assert (
        undone_projection.session.project.sequence.program_settings
        == original_settings
    )
    assert undone_projection.snapshot.project_revision > (
        initial_projection.snapshot.project_revision
    )

    redone = dispatch(CommandId.EDIT_REDO)
    assert redone.project_edit_result.status is ProjectEditStatus.COMMITTED
    after_redo = advance(Time.seconds(2))
    assert after_redo is not None
    _, redone_projection, redone_advanced = after_redo
    assert redone_advanced is False
    assert redone_projection.session.project.sequence.program_settings == _settings(
        1_280
    )
    assert redone_projection.snapshot.project_revision > (
        undone_projection.snapshot.project_revision
    )
