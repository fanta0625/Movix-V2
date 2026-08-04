from __future__ import annotations

from pathlib import Path
from typing import Callable
from uuid import uuid4

try:
    from PySide6.QtCore import QObject, QTimer
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the viewer."
        ) from error
    raise

from movix.app import (
    CommandId,
    CommandOwnerError,
    CommandStateSnapshot,
    ExportCommandObservation,
    ExportStartCommandPayload,
    ExitTaskAction,
    ExitTaskKind,
    ExitTaskObservation,
    ExitTaskPhase,
)
from movix.core import EntityId, ProgramCanvas, Project
from movix.export import (
    ExportBackendPort,
    ExportCoordinator,
    ExportCoordinatorError,
    ExportError,
    ExportReceipt,
    ExportState,
    ExportStatus,
    LIBX264_REFERENCE_V1,
    PyAVExportBackend,
    SourceRevisionContext,
    STANDARD_H264_SDR_V2,
)

from .export_panel import ExportPanel


_ACTIVE_EXPORT_STATUSES = frozenset(
    {ExportStatus.PREFLIGHT, ExportStatus.RUNNING, ExportStatus.CANCELLING}
)


class _WorkspaceExportRuntime(QObject):
    """Exact per-tab Export composition; Coordinator owns job truth."""

    def __init__(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        project: Project,
        project_path: Path,
        panel: ExportPanel,
        parent: QObject,
        command_callback: Callable[[CommandId], None],
        observation_callback: Callable[
            ["_WorkspaceExportRuntime", ExportCommandObservation, EntityId | None, EntityId | None],
            bool,
        ],
        backend: ExportBackendPort | None = None,
        poll_interval_ms: int = 50,
    ) -> None:
        super().__init__(parent)
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._project_id = project.id
        self._timeline_id = project.sequence.timeline_id
        self._project_path = project_path
        self._program_canvas = project.sequence.program_settings.canvas
        self._panel = panel
        self._command_callback = command_callback
        self._observation_callback = observation_callback
        self._coordinator = ExportCoordinator(
            project=project,
            timeline_id=self._timeline_id,
            backend=backend if backend is not None else PyAVExportBackend(),
            profile_family=STANDARD_H264_SDR_V2,
            provider_variant=LIBX264_REFERENCE_V1,
            source_context=_source_context(project_path),
        )
        self._binding_token = object()
        self._closed = False
        self._lease_id: EntityId | None = None
        self._lease_job_id: EntityId | None = None
        self._last_observation: ExportCommandObservation | None = None
        self._task_observation_id: EntityId | None = None
        self._task_cancel_requested = False
        self._timer = QTimer(self)
        self._timer.setInterval(poll_interval_ms)
        self._timer.timeout.connect(self.pump)
        panel._product_bind(self._binding_token)
        start, cancel, retry, open_output = panel._product_command_buttons()
        self._button_connections = (
            (start.clicked, lambda: self._emit_command(CommandId.EXPORT_START)),
            (cancel.clicked, lambda: self._emit_command(CommandId.EXPORT_CANCEL)),
            (retry.clicked, lambda: self._emit_command(CommandId.EXPORT_RETRY)),
            (
                open_output.clicked,
                lambda: self._emit_command(CommandId.EXPORT_OPEN_OUTPUT),
            ),
        )
        for signal, slot in self._button_connections:
            signal.connect(slot)
        self.pump()

    @property
    def coordinator(self) -> ExportCoordinator:
        return self._coordinator

    @property
    def panel(self) -> ExportPanel:
        return self._panel

    @property
    def project_path(self) -> Path:
        return self._project_path

    @property
    def is_closed(self) -> bool:
        return self._closed

    def observe_export(self) -> ExportCommandObservation:
        state, request, receipt = self._read_coherent_truth()
        if state.status in _ACTIVE_EXPORT_STATUSES:
            return ExportCommandObservation(
                self._tab_id,
                self._session_id,
                self._runtime_id,
                self._runtime_generation,
                _require_job_id(state),
                state.status in {ExportStatus.PREFLIGHT, ExportStatus.RUNNING},
                None,
                None,
            )
        if (
            state.status in {ExportStatus.ERROR, ExportStatus.CANCELLED}
            and request is not None
        ):
            return ExportCommandObservation(
                self._tab_id,
                self._session_id,
                self._runtime_id,
                self._runtime_generation,
                None,
                False,
                _require_job_id(state),
                None,
            )
        if state.status is ExportStatus.COMPLETED:
            if receipt is None or receipt.job_id != state.job_id:
                raise RuntimeError("Completed Export lost its exact receipt")
            target = Path(receipt.target_path)
            if not target.is_absolute() or target != target.resolve():
                raise ValueError("Completed Export target is not canonical absolute")
            return ExportCommandObservation(
                self._tab_id,
                self._session_id,
                self._runtime_id,
                self._runtime_generation,
                None,
                False,
                None,
                str(target),
            )
        return ExportCommandObservation(
            self._tab_id,
            self._session_id,
            self._runtime_id,
            self._runtime_generation,
            None,
            False,
            None,
            None,
        )

    def start_export(
        self, payload: ExportStartCommandPayload
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        self._ensure_open()
        try:
            state = self._coordinator._start_for_program(
                target_path=str(payload.target),
                replace_existing=payload.replace_existing,
            )
        except ExportCoordinatorError as error:
            return self.observe_export(), None, _coordinator_error(error, "start")
        self._project_panel(state)
        if state.status is ExportStatus.ERROR and self._coordinator.last_request is None:
            return self.observe_export(), None, _state_error(state, "start")
        return self.observe_export(), _require_job_id(state), None

    def cancel_export(
        self,
    ) -> tuple[ExportCommandObservation, EntityId, CommandOwnerError | None]:
        self._ensure_open()
        before = self._coordinator.state
        job_id = _require_job_id(before)
        state = self._coordinator.cancel()
        self._project_panel(state)
        return self.observe_export(), job_id, None

    def retry_export(
        self,
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        self._ensure_open()
        try:
            state = self._coordinator.retry()
        except ExportCoordinatorError as error:
            return self.observe_export(), None, _coordinator_error(error, "retry")
        self._project_panel(state)
        return self.observe_export(), _require_job_id(state), None

    def commit_export_launch(self, lease_id: EntityId, job_id: EntityId) -> None:
        self._ensure_open()
        if self._lease_id is not None or self._lease_job_id is not None:
            raise RuntimeError("Export runtime already owns a launch capability")
        state = self._coordinator.state
        if state.job_id != job_id:
            raise RuntimeError("Export launch job identity changed before lease binding")
        self._lease_id = lease_id
        self._lease_job_id = job_id
        self._task_observation_id = f"export-task-{uuid4().hex}"
        self._task_cancel_requested = False
        self.pump()

    def observe_exit_task(self) -> ExitTaskObservation | None:
        state = self._coordinator.state
        if state.status not in _ACTIVE_EXPORT_STATUSES:
            return None
        task_id = self._task_observation_id
        if task_id is None or state.job_id != self._lease_job_id:
            raise RuntimeError("Active Export lacks its task observation identity")
        cancelling = state.status is ExportStatus.CANCELLING
        allowed = (
            (ExitTaskAction.WAIT,)
            if cancelling
            else (ExitTaskAction.WAIT, ExitTaskAction.CANCEL)
        )
        return ExitTaskObservation(
            task_id,
            ExitTaskKind.EXPORT,
            (
                ExitTaskPhase.CANCELLATION_REQUESTED
                if cancelling
                else ExitTaskPhase.RUNNING
            ),
            "Export",
            "Cancellation requested" if cancelling else "Running",
            allowed,
            tuple(
                (
                    action,
                    (
                        "Wait for Export to reach a real terminal state"
                        if action is ExitTaskAction.WAIT
                        else "Request cooperative Export cancellation and wait for terminal"
                    ),
                )
                for action in allowed
            ),
        )

    def request_exit_task_action(
        self,
        task_observation_id: EntityId,
        action: ExitTaskAction,
    ) -> None:
        task = self.observe_exit_task()
        if task is None or task.task_observation_id != task_observation_id:
            raise RuntimeError("Export task action correlation is stale")
        if action not in task.allowed:
            raise ValueError("Export task action is not supported")
        if action is ExitTaskAction.CANCEL:
            if self._task_cancel_requested:
                raise RuntimeError("Export cancellation was already requested")
            self._task_cancel_requested = True
            self._coordinator.cancel()

    def refresh_project(self, project: Project, project_path: Path) -> None:
        self._ensure_open()
        if project.id != self._project_id or project.sequence.timeline_id != self._timeline_id:
            raise ValueError("Export runtime Project identity cannot change")
        self._coordinator._refresh_project(
            project,
            source_context=_source_context(project_path),
        )
        self._project_path = project_path
        self._program_canvas = project.sequence.program_settings.canvas
        self.pump()

    def project_command_snapshot(self, snapshot: CommandStateSnapshot) -> None:
        commands = (
            CommandId.EXPORT_START,
            CommandId.EXPORT_CANCEL,
            CommandId.EXPORT_RETRY,
            CommandId.EXPORT_OPEN_OUTPUT,
        )
        presentations = []
        for command_id in commands:
            state = snapshot.state_for(command_id)
            reason = "" if state.reason_code is None else state.reason_code.value
            presentations.append((state.enabled, state.visible, reason))
        self._panel._product_project_commands(
            self._binding_token,
            tuple(presentations),
        )

    def pump(self) -> None:
        if self._closed:
            return
        state = self._coordinator.state
        observation = self.observe_export()
        self._project_panel(state)
        terminal_lease = None
        terminal_job = None
        if (
            self._lease_id is not None
            and self._lease_job_id is not None
            and state.status not in _ACTIVE_EXPORT_STATUSES
            and state.job_id == self._lease_job_id
        ):
            terminal_lease = self._lease_id
            terminal_job = self._lease_job_id
            self._lease_id = None
            self._lease_job_id = None
        if observation != self._last_observation or terminal_lease is not None:
            self._last_observation = observation
            self._observation_callback(
                self,
                observation,
                terminal_lease,
                terminal_job,
            )
        if state.status in _ACTIVE_EXPORT_STATUSES:
            self._timer.start()
        else:
            self._timer.stop()

    def close(self) -> None:
        if self._closed:
            return
        if self._coordinator.has_active_job or self._lease_id is not None:
            raise RuntimeError("Active Export must reach terminal before runtime teardown")
        self._timer.stop()
        for signal, slot in self._button_connections:
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        state = self._coordinator.close()
        self._project_panel(state)
        self._panel._product_release(self._binding_token)
        self._closed = True

    def _emit_command(self, command_id: CommandId) -> None:
        if not self._closed:
            self._command_callback(command_id)

    def _project_panel(self, state: ExportState) -> None:
        request = self._coordinator.last_request
        receipt = self._coordinator.receipt
        canvas = self._program_canvas
        current = _canvas_text(canvas)
        job = current
        if request is not None:
            video = request.plan.preset.video
            job = f"冻结任务：{video.width}×{video.height} @ {video.frame_rate.numerator}/{video.frame_rate.denominator}"
        self._panel._product_project_task(
            self._binding_token,
            state=state,
            current_canvas_row=0,
            job_canvas_text=(f"当前工程：{current}" if request is None else job),
            receipt_output_size_bytes=(
                None if not isinstance(receipt, ExportReceipt) else receipt.output_size_bytes
            ),
        )

    def _read_coherent_truth(
        self,
    ) -> tuple[ExportState, object | None, ExportReceipt | None]:
        for _attempt in range(8):
            before = self._coordinator.state
            request = self._coordinator.last_request
            receipt = self._coordinator.receipt
            after = self._coordinator.state
            if before == after:
                return after, request, receipt
        raise RuntimeError("ExportCoordinator observation did not stabilize")

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Export runtime is closed")


def _source_context(project_path: Path) -> SourceRevisionContext:
    return SourceRevisionContext(str(project_path.parent.resolve()))


def _require_job_id(state: ExportState) -> EntityId:
    if not isinstance(state.job_id, str) or not state.job_id.strip():
        raise RuntimeError("ExportState has no exact job identity")
    return state.job_id


def _coordinator_error(error: ExportCoordinatorError, phase: str) -> CommandOwnerError:
    return CommandOwnerError("export", error.code.value, error.message, phase=phase)


def _state_error(state: ExportState, phase: str) -> CommandOwnerError:
    error = state.error
    if not isinstance(error, ExportError):
        raise RuntimeError("Export ERROR state has no typed error")
    return CommandOwnerError(
        "export",
        error.code,
        error.message,
        phase=phase,
        details=error.details,
    )


def _canvas_text(canvas: ProgramCanvas) -> str:
    ratio = canvas.pixel_aspect_ratio
    return (
        f"{canvas.width_pixels}×{canvas.height_pixels} "
        f"PAR {ratio.numerator}/{ratio.denominator}"
    )


__all__: list[str] = []
