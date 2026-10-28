from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable
from uuid import uuid4

try:
    from PySide6.QtCore import QEventLoop, QObject, Qt, QTimer, Signal, Slot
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
    ProjectSession,
)
from movix.app.media_observation_planning import (
    _build_media_observation_batch_plan_with_result,
)
from movix.core import (
    EntityId,
    LocalFileObservation,
    ProgramCanvas,
    Project,
)
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportBackendPort,
    ExportCoordinator,
    ExportCoordinatorError,
    ExportError,
    ExportPlanErrorCode,
    ExportProgramPreflightResult,
    ExportPhase,
    ExportReceipt,
    ExportState,
    ExportStatus,
    ExportTargetObservationError,
    LIBX264_REFERENCE_V1,
    PyAVExportBackend,
    STANDARD_H264_SDR_V2,
    CaptionBurnInBlockReason,
    build_caption_sidecar_plan,
    evaluate_caption_burn_in,
    evaluate_export_program_preflight,
    export_caption_sidecar as _publish_caption_sidecar,
    local_file_publication_issue,
    observe_local_file,
)
from movix.app import CaptionSidecarCommandPayload
from movix.export.preflight import _export_result_issue_code
from movix.media import (
    MediaObservationBatchDelivery,
    MediaObservationBatchSubscription,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaObservationOwner,
)
from .export_panel import ExportPanel


_ACTIVE_EXPORT_STATUSES = frozenset(
    {ExportStatus.PREFLIGHT, ExportStatus.RUNNING, ExportStatus.CANCELLING}
)
_EXPORT_ADMISSION_CATEGORY = "export_preflight_or_plan_failure"
_EXPORT_ADMISSION_ORIGIN = "workspace_export_runtime"
_EXPORT_ADMISSION_FALLBACK = "export_admission_unavailable"
_EXPORT_ADMISSION_FALLBACK_MESSAGE = "Export admission is unavailable."
_EXPORT_PLAN_CODES = frozenset(
    {
        "invalid_project_type",
        "core_graph_invalid",
        "project_snapshot_mismatch",
        "project_id_mismatch",
        "sequence_id_mismatch",
        "graph_id_mismatch",
        "negative_time",
        "range_empty",
        "range_reversed",
        "range_starts_at_or_after_eos",
        "range_crosses_eos",
        "audio_only_program",
        "independent_audio_clip",
        "unrecognized_core_object",
        "unrecognized_core_enum",
        "required_semantic_fact_missing",
        *(code.value for code in ExportPlanErrorCode),
    }
)
_EXPORT_DELIVERY_CODES = frozenset(
    {
        "unsupported_locator",
        "target_not_addressable_on_host",
        "invalid_location",
        "media_file_missing",
        "media_access_denied",
        "media_not_file",
        "media_open_failed",
        "media_probe_failed",
        "media_dependency_missing",
        "observation_changed",
        "cadence_evidence_incomplete",
        "worker_failed",
    }
)
_EXPORT_PREFLIGHT_CODES = frozenset(
    {
        "media_missing",
        "media_offline",
        "media_changed",
        "media_observation_unknown",
        "media_observation_failed",
        "media_decode_failed",
        "media_decode_unknown",
        "binding_missing",
        "binding_index_mismatch",
        "binding_kind_mismatch",
        "binding_format_id_mismatch",
        "source_presentation_timing_missing",
        "source_declaration_fact_missing",
        "source_declaration_mismatch",
        "video_coded_raster_missing",
        "video_pixel_aspect_ratio_missing",
        "capability_unsupported",
        "capability_unknown",
        "consumer_kind_mismatch",
        "correlation_component_mismatch",
        "foreign_origin_component",
        "component_revision_mismatch",
        "missing_asset_evidence",
        "duplicate_asset_evidence",
        "unexpected_asset_evidence",
        "contradictory_asset_evidence",
        "missing_stream_evidence",
        "duplicate_stream_evidence",
        "unexpected_stream_evidence",
        "contradictory_stream_evidence",
        "missing_capability_evidence",
        "duplicate_capability_evidence",
        "unexpected_capability_evidence",
        "contradictory_capability_evidence",
        "color_confirmation_required",
        "color_conflict",
        "color_unsupported",
        "color_unknown",
        "color_stale",
        "color_binding_mismatch",
        "lut_missing",
        "lut_size_mismatch",
    }
)
_EXPORT_PHASE_CODES = {
    "plan": _EXPORT_PLAN_CODES,
    "delivery": _EXPORT_DELIVERY_CODES,
    "preflight": _EXPORT_PREFLIGHT_CODES,
}
_EXPORT_STABLE_MESSAGES = {
    **{code: "Export program or plan is not valid." for code in _EXPORT_PLAN_CODES},
    **{code: "Export media admission failed." for code in _EXPORT_DELIVERY_CODES},
    **{code: "Export preflight is blocked." for code in _EXPORT_PREFLIGHT_CODES},
}
_EXPORT_STABLE_MESSAGES.update(
    {
        "color_confirmation_required": (
            "Export blocked: confirm the input color for every video source."
        ),
        "color_conflict": (
            "Export blocked: a source reports conflicting color metadata."
        ),
        "color_unsupported": (
            "Export blocked: a source is outside the supported SDR BT.709 "
            "limited envelope."
        ),
        "color_unknown": (
            "Export blocked: a source color cannot be classified from fresh "
            "evidence."
        ),
        "color_stale": (
            "Export blocked: a saved input color decision is stale for the "
            "changed media."
        ),
        "color_binding_mismatch": (
            "Export blocked: source color evidence no longer matches the "
            "bound stream."
        ),
        "lut_missing": (
            "Export blocked: an applied creative LUT is not available in the "
            "LUT library."
        ),
        "lut_size_mismatch": (
            "Export blocked: an applied creative LUT does not match the "
            "recorded grid size."
        ),
    }
)
_EXPORT_BACKEND_CATEGORY = "export_backend_failure"
_EXPORT_BACKEND_ORIGIN = "workspace_export_runtime"
_EXPORT_BACKEND_CAUGHT_CODE = "export_backend_exception"
_EXPORT_BACKEND_STABLE_MESSAGES = {
    ExportBackendErrorCode.PROFILE_NOT_FOUND.value: "Export provider configuration is unavailable.",
    ExportBackendErrorCode.PROVIDER_UNAVAILABLE.value: "Export provider is unavailable.",
    ExportBackendErrorCode.PROVIDER_UNSUPPORTED_PLAN.value: "The selected Export provider cannot handle this plan.",
    ExportBackendErrorCode.INVALID_COLOR_CONTRACT.value: "Export color configuration is invalid.",
    ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED.value: "Export source color configuration is unsupported.",
    ExportBackendErrorCode.MEDIA_BINDING_MISSING.value: "Export media binding is missing.",
    ExportBackendErrorCode.MEDIA_BINDING_INDEX_MISSING.value: "Export media binding is invalid.",
    ExportBackendErrorCode.MEDIA_BINDING_KIND_MISMATCH.value: "Export media binding is invalid.",
    ExportBackendErrorCode.MEDIA_BINDING_ID_MISMATCH.value: "Export media binding is invalid.",
    ExportBackendErrorCode.MEDIA_OFFLINE.value: "Export source media is unavailable.",
    ExportBackendErrorCode.RELATIVE_MEDIA_URI_WITHOUT_PROJECT.value: "Export source media cannot be resolved.",
    ExportBackendErrorCode.MEDIA_REVISION_UNVERIFIABLE.value: "Export source media could not be verified.",
    ExportBackendErrorCode.MEDIA_CHANGED.value: "Export source media changed during the run.",
    ExportBackendErrorCode.DECODER_FAILED.value: "Export media decoding failed.",
    ExportBackendErrorCode.RESAMPLE_FAILED.value: "Export audio processing failed.",
    ExportBackendErrorCode.ENCODER_UNAVAILABLE.value: "Export encoder is unavailable.",
    ExportBackendErrorCode.MUXER_UNAVAILABLE.value: "Export container writer is unavailable.",
    ExportBackendErrorCode.FILTER_UNAVAILABLE.value: "Export video filter is unavailable.",
    ExportBackendErrorCode.ENCODER_OPEN_FAILED.value: "Export encoder could not be opened.",
    ExportBackendErrorCode.OPTION_REJECTED.value: "Export encoder rejected its configuration.",
    ExportBackendErrorCode.CAPTION_FONT_UNAVAILABLE.value: "Export blocked: the main Caption Track font or glyph coverage is not reliable. Replace the font or fix the text.",
    ExportBackendErrorCode.CAPTION_NO_MAIN_TRACK.value: "Export blocked: no main Caption Track is selected.",
    ExportBackendErrorCode.CAPTION_NO_CUES.value: "Export blocked: the main Caption Track has no cues.",
    ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE.value: "The SRT sidecar could not be written.",
    ExportBackendErrorCode.TIMESTAMP_VIOLATION.value: "Export timing validation failed.",
    ExportBackendErrorCode.FRAME_COUNT_MISMATCH.value: "Export frame validation failed.",
    ExportBackendErrorCode.ENCODE_FAILED.value: "Export encoding failed.",
    ExportBackendErrorCode.MUXER_WRITE_FAILED.value: "Export output writing failed.",
    ExportBackendErrorCode.OUTPUT_VALIDATION_FAILED.value: "Export output validation failed.",
    ExportBackendErrorCode.TARGET_EXISTS.value: "Export target already exists.",
    ExportBackendErrorCode.TARGET_INVALID.value: "Export target is not available.",
    ExportBackendErrorCode.TARGET_STALE.value: (
        "Export target changed after the overwrite confirmation."
    ),
    ExportBackendErrorCode.DISK_FULL.value: "Export cannot write because the disk is full.",
    ExportBackendErrorCode.PERMISSION_DENIED.value: "Export cannot write to the target.",
    ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED.value: "Export cannot publish the target safely.",
    "export_target_unobservable": (
        "Export cannot read the target path; check its permissions."
    ),
    ExportBackendErrorCode.CANCELLED.value: "Export was cancelled.",
    ExportBackendErrorCode.BACKEND_UNEXPECTED.value: "Export backend failed unexpectedly.",
}
_EXPORT_COORDINATOR_STABLE_MESSAGES = {
    "export_job_active": "Another Export is already running.",
    "export_coordinator_closed": "Export is no longer available.",
    "export_retry_unavailable": "There is no failed Export job to retry.",
}


@dataclass(frozen=True, slots=True)
class _ExportAdmissionCorrelation:
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    request_id: str
    request_revision: int
    batch: str = "-"
    batch_revision: int | None = None
    subscription: str = "-"
    job: str = "-"


@dataclass(frozen=True, slots=True)
class _PendingExportBackendDiagnostic:
    code: str
    phase: ExportPhase
    late_discarded: bool
    exception: BaseException | None = None


class _DeferredExportBackend:
    """Instantiate the real backend only after final media admission."""

    def __init__(self, factory: Callable[[], ExportBackendPort]) -> None:
        self._factory = factory
        self._backend: ExportBackendPort | None = None

    def run(self, request, callbacks):
        if self._backend is None:
            self._backend = self._factory()
        return self._backend.run(request, callbacks)

    def cancel(self, job_id: str) -> None:
        if self._backend is not None:
            self._backend.cancel(job_id)

    def close(self) -> None:
        if self._backend is not None:
            self._backend.close()


class _ObservationSignals(QObject):
    completed = Signal(object)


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
        project_revision: int,
        session: ProjectSession,
        project_path: Path,
        panel: ExportPanel,
        parent: QObject,
        command_callback: Callable[[CommandId], None],
        observation_callback: Callable[
            ["_WorkspaceExportRuntime", ExportCommandObservation, EntityId | None, EntityId | None],
            bool,
        ],
        observation_owner: MediaObservationOwner,
        diagnostics_observer: object | None = None,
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
        self._project = project
        self._project_revision = project_revision
        self._session = session
        self._job_project: Project | None = None
        self._job_project_revision: int | None = None
        self._job_source_context: tuple[str, int] | None = None
        self._job_program: object | None = None
        self._project_path = project_path
        self._program_canvas = project.sequence.program_settings.canvas
        self._panel = panel
        self._command_callback = command_callback
        self._observation_callback = observation_callback
        self._observation_owner = observation_owner
        self._diagnostics_observer = diagnostics_observer
        self._coordinator = ExportCoordinator(
            backend=(
                backend
                if backend is not None
                else _DeferredExportBackend(PyAVExportBackend)
            ),
            profile_family=STANDARD_H264_SDR_V2,
            provider_variant=LIBX264_REFERENCE_V1,
        )
        self._coordinator._bind_backend_diagnostics_observer(
            self._receive_backend_diagnostics
        )
        self._binding_token = object()
        self._closed = False
        self._lease_id: EntityId | None = None
        self._lease_job_id: EntityId | None = None
        self._last_observation: ExportCommandObservation | None = None
        self._task_observation_id: EntityId | None = None
        self._task_cancel_requested = False
        self._batch_subscription: MediaObservationBatchSubscription | None = None
        self._batch_wait_loop: QEventLoop | None = None
        self._batch_delivery: MediaObservationBatchDelivery | None = None
        self._batch_wait_error: CommandOwnerError | None = None
        self._request_revision = 0
        self._last_admission_correlation: _ExportAdmissionCorrelation | None = None
        self._backend_correlations: dict[
            str,
            tuple[_ExportAdmissionCorrelation, EntityId | None],
        ] = {}
        self._pending_backend_diagnostics: dict[
            str,
            _PendingExportBackendDiagnostic,
        ] = {}
        self._backend_launch_handoff_job_id: str | None = None
        self._signals = _ObservationSignals(self)
        self._signals.completed.connect(
            self._receive_batch,
            Qt.ConnectionType.QueuedConnection,
        )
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

    def retry_target(self) -> Path | None:
        """Return the frozen retry target while a failed job is retryable."""
        state, request, _receipt = self._read_coherent_truth()
        if (
            state.status not in {ExportStatus.ERROR, ExportStatus.CANCELLED}
            or request is None
        ):
            return None
        return Path(request.target_path)

    def start_export(
        self, payload: ExportStartCommandPayload
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        self._ensure_open()
        if not self._coordinator.has_active_job:
            self._retire_backend_diagnostic_window()
        if payload.observation is None:
            self._last_admission_correlation = None
            return (
                self.observe_export(),
                None,
                CommandOwnerError(
                    "export",
                    "export_target_unobservable",
                    "The Export target could not be observed",
                    phase="start",
                    details=(("path", str(payload.target)),),
                ),
            )
        observation = payload.observation
        admission = self._preflight(
            self._project,
            self._project_revision,
            f"export-{self._runtime_id}-{self._project_revision}",
            None,
        )
        preflight_error = (
            admission if isinstance(admission, CommandOwnerError) else None
        )
        program = None if preflight_error is not None else admission
        if preflight_error is not None or program is None:
            assert preflight_error is not None
            return self.observe_export(), None, preflight_error
        authorization = _target_authorization_error(
            observation,
            phase="start",
        )
        if authorization is not None:
            self._last_admission_correlation = None
            return self.observe_export(), None, authorization
        try:
            state = self._coordinator.start(
                program=program,
                target_path=str(payload.target),
                target_observation=observation,
            )
        except ExportCoordinatorError as error:
            self._last_admission_correlation = None
            return self.observe_export(), None, _coordinator_error(error, "start")
        self._project_panel(state)
        if state.status is ExportStatus.ERROR and self._coordinator.last_request is None:
            if (
                isinstance(state.error, ExportError)
                and state.error.phase == "plan"
                and state.error.code in _EXPORT_PLAN_CODES
            ):
                correlation = self._last_admission_correlation
                if correlation is not None:
                    self._observe_export_failure(
                        code=state.error.code,
                        phase="plan",
                        correlation=correlation,
                        job=state.job_id,
                    )
            self._last_admission_correlation = None
            return self.observe_export(), None, _state_error(state, "start")
        context = self._session._observe_source_context()
        self._job_project = self._project
        self._job_project_revision = self._project_revision
        self._job_source_context = (
            context.source_context_id,
            context.source_context_revision,
        )
        self._job_program = program
        correlation = self._last_admission_correlation
        if correlation is not None:
            self._remember_backend_correlation(
                state.job_id,
                replace(correlation, job=state.job_id),
            )
        self._last_admission_correlation = None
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
        payload: ExportStartCommandPayload | None,
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        self._ensure_open()
        if not self._coordinator.has_active_job:
            self._retire_backend_diagnostic_window()
        frozen = self._coordinator.last_request
        if frozen is None:
            return (
                self.observe_export(),
                None,
                CommandOwnerError(
                    "export",
                    "retry_unavailable",
                    "There is no frozen Export request to retry",
                    phase="retry",
                ),
            )
        if payload is not None and str(payload.target) != frozen.target_path:
            self._last_admission_correlation = None
            return (
                self.observe_export(),
                None,
                CommandOwnerError(
                    "export",
                    "export_target_stale",
                    "Retry target does not match the frozen Export target",
                    phase="retry",
                    details=(("reason", "target_changed"),),
                ),
            )
        if payload is not None:
            if payload.observation is None:
                self._last_admission_correlation = None
                return (
                    self.observe_export(),
                    None,
                    CommandOwnerError(
                        "export",
                        "export_target_unobservable",
                        "The Export target could not be observed",
                        phase="retry",
                        details=(("path", str(payload.target)),),
                    ),
                )
            observation = payload.observation
        else:
            # No user confirmation was captured. A fresh observation may only
            # authorize a no-clobber publication of a still-missing target.
            try:
                observation = observe_local_file(frozen.target_path)
            except ExportTargetObservationError:
                self._last_admission_correlation = None
                return (
                    self.observe_export(),
                    None,
                    CommandOwnerError(
                        "export",
                        "export_target_unobservable",
                        "The Export target could not be observed",
                        phase="retry",
                        details=(("path", frozen.target_path),),
                    ),
                )
        if (
            self._job_project is None
            or self._job_project_revision is None
            or self._job_source_context is None
            or self._job_program is None
        ):
            return (
                self.observe_export(),
                None,
                CommandOwnerError(
                    "export",
                    "retry_unavailable",
                    "There is no frozen Export Program to retry",
                    phase="retry",
                ),
            )
        admission = self._preflight(
            self._job_project,
            self._job_project_revision,
            f"export-retry-{self._runtime_id}-{self._job_project_revision}",
            self._job_source_context,
        )
        preflight_error = (
            admission if isinstance(admission, CommandOwnerError) else None
        )
        program = None if preflight_error is not None else admission
        if preflight_error is not None:
            return self.observe_export(), None, preflight_error
        if program != self._job_program:
            self._last_admission_correlation = None
            return (
                self.observe_export(),
                None,
                CommandOwnerError(
                    "export",
                    "delivery_program_changed",
                    "Frozen Export Program no longer matches fresh preflight",
                    phase="preflight",
                ),
            )
        authorization = _target_authorization_error(
            observation,
            phase="retry",
        )
        if authorization is not None:
            self._last_admission_correlation = None
            return self.observe_export(), None, authorization
        try:
            state = self._coordinator.retry(observation)
        except ExportCoordinatorError as error:
            self._last_admission_correlation = None
            return self.observe_export(), None, _coordinator_error(error, "retry")
        self._project_panel(state)
        correlation = self._last_admission_correlation
        if correlation is not None:
            self._remember_backend_correlation(
                state.job_id,
                replace(correlation, job=state.job_id),
            )
        self._last_admission_correlation = None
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
        correlation = self._backend_correlations.get(job_id)
        if correlation is not None:
            self._backend_correlations[job_id] = (correlation[0], lease_id)
        self._flush_pending_backend_diagnostics(job_id)
        self._backend_launch_handoff_job_id = None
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

    def refresh_project(
        self,
        project: Project,
        project_path: Path,
        project_revision: int,
    ) -> None:
        self._ensure_open()
        if project.id != self._project_id or project.sequence.timeline_id != self._timeline_id:
            raise ValueError("Export runtime Project identity cannot change")
        if not self._coordinator.has_active_job:
            self._retire_backend_diagnostic_window()
        self._invalidate_batch(stale=True)
        self._project = project
        self._project_revision = project_revision
        self._project_path = project_path
        self._program_canvas = project.sequence.program_settings.canvas
        self.pump()

    def _preflight(
        self,
        project: Project,
        project_revision: int,
        request_id: str,
        source_context: tuple[str, int] | None = None,
    ) -> object | CommandOwnerError:
        self._last_admission_correlation = None
        context = self._session._observe_source_context()
        context_id, context_revision = source_context or (
            context.source_context_id,
            context.source_context_revision,
        )
        self._request_revision += 1
        correlation = _ExportAdmissionCorrelation(
            tab_id=self._tab_id,
            session_id=self._session_id,
            runtime_id=self._runtime_id,
            runtime_generation=self._runtime_generation,
            project_id=project.id,
            project_revision=project_revision,
            source_context_id=context_id,
            source_context_revision=context_revision,
            request_id=request_id,
            request_revision=self._request_revision,
        )
        try:
            planning = _build_media_observation_batch_plan_with_result(
                project,
                session_id=self._session_id,
                project_revision=project_revision,
                tab_id=self._tab_id,
                runtime_id=self._runtime_id,
                runtime_generation=self._runtime_generation,
                source_context_id=context_id,
                source_context_revision=context_revision,
            )
            plan = planning.plan
        except Exception as error:
            self._observe_export_failure(
                code="export_plan_exception",
                phase="plan",
                correlation=correlation,
                exception=error,
            )
            return CommandOwnerError(
                "export",
                "media_observation_unavailable",
                "Export admission is unavailable.",
                phase="plan",
            )
        if planning.issue_code is not None:
            code = planning.issue_code
            safe_code = code if code in _EXPORT_PLAN_CODES else "export_invalid_project"
            self._observe_export_failure(
                code=safe_code,
                phase="plan",
                correlation=correlation,
            )
            return CommandOwnerError(
                "export",
                safe_code,
                _stable_export_message(safe_code, "plan"),
                phase="plan",
            )
        loop = QEventLoop(self)
        self._batch_wait_loop = loop
        self._batch_delivery = None
        self._batch_wait_error = None
        try:
            self._batch_subscription = self._observation_owner.subscribe_batch(
                plan.request,
                self._signals.completed.emit,
            )
            QTimer.singleShot(30_000, loop.quit)
            loop.exec()
        except Exception as error:
            self._observe_export_failure(
                code="export_subscribe_exception",
                phase="subscribe",
                correlation=correlation,
                exception=error,
            )
            return CommandOwnerError(
                "export",
                "media_observation_unavailable",
                "Export media admission is unavailable.",
                phase="subscribe",
            )
        finally:
            self._batch_wait_loop = None
            subscription = self._batch_subscription
            if subscription is not None:
                self._observation_owner.cancel_batch(subscription)
            self._batch_subscription = None
        if self._batch_wait_error is not None:
            return self._batch_wait_error
        batch = self._batch_delivery
        self._batch_delivery = None
        if batch is None:
            return CommandOwnerError(
                "export",
                "media_observation_timeout",
                "Media observation did not produce a final batch result",
                phase="preflight",
            )
        if batch.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return CommandOwnerError(
                "export",
                batch.lifecycle.value,
                "Media observation did not reach a final result",
                phase="preflight",
            )
        try:
            delivery_correlation = _ExportAdmissionCorrelation(
                tab_id=correlation.tab_id,
                session_id=correlation.session_id,
                runtime_id=correlation.runtime_id,
                runtime_generation=correlation.runtime_generation,
                project_id=correlation.project_id,
                project_revision=correlation.project_revision,
                source_context_id=correlation.source_context_id,
                source_context_revision=correlation.source_context_revision,
                request_id=correlation.request_id,
                request_revision=correlation.request_revision,
                batch=batch.evidence_set_id,
                batch_revision=batch.revision,
                subscription=batch.subscription_id,
            )
            failed_member = next(
                (
                    member
                    for member in batch.members
                    if (
                        member.lifecycle is MediaObservationLifecycle.FAILED
                        and member.failure is not None
                    )
                ),
                None,
            )
            failure_code = (
                None
                if failed_member is None
                else failed_member.failure.reason.value
            )
            failed_result = None if failed_member is None else failed_member.result
        except Exception as error:
            self._observe_export_failure(
                code="export_delivery_exception",
                phase="delivery",
                correlation=correlation,
                exception=error,
            )
            return CommandOwnerError(
                "export",
                "media_observation_unavailable",
                "Export media admission is unavailable.",
                phase="delivery",
            )
        if failure_code in _EXPORT_DELIVERY_CODES:
            self._observe_export_failure(
                code=failure_code,
                phase="delivery",
                correlation=delivery_correlation,
            )
        if (
            failure_code == MediaObservationFailureReason.WORKER_FAILED.value
            and failed_result is None
        ):
            return CommandOwnerError(
                "export",
                MediaObservationFailureReason.WORKER_FAILED.value,
                _stable_export_message(
                    MediaObservationFailureReason.WORKER_FAILED.value,
                    "delivery",
                ),
                phase="preflight",
            )
        try:
            result = evaluate_export_program_preflight(
                project,
                session_id=self._session_id,
                project_revision=project_revision,
                tab_id=self._tab_id,
                runtime_id=self._runtime_id,
                runtime_generation=self._runtime_generation,
                source_context_id=plan.scope.source_context_id,
                source_context_revision=plan.scope.source_context_revision,
                request_id=request_id,
                batch=batch,
                request_revision=self._request_revision,
            )
            if not isinstance(result, ExportProgramPreflightResult):
                raise TypeError("Export adapter returned an unsupported result")
        except Exception as error:
            self._observe_export_failure(
                code="export_preflight_exception",
                phase="preflight",
                correlation=delivery_correlation,
                exception=error,
            )
            return CommandOwnerError(
                "export",
                "media_preflight_invalid",
                "Export preflight is unavailable.",
                phase="preflight",
            )
        if result.program is not None:
            caption_error = self._caption_burn_in_error(result.program)
            if caption_error is not None:
                self._observe_export_failure(
                    code=caption_error.code,
                    phase="preflight",
                    correlation=delivery_correlation,
                )
                return caption_error
            self._last_admission_correlation = delivery_correlation
            return result.program
        status = getattr(getattr(result.result, "status", None), "value", None)
        if status == "stale":
            code, message = _preflight_error(result.result)
            return CommandOwnerError("export", code, message, phase="preflight")
        code = _export_result_issue_code(result.result)
        if code in _EXPORT_PLAN_CODES:
            phase = "plan"
        elif code in _EXPORT_PREFLIGHT_CODES:
            phase = "preflight"
        else:
            phase = "preflight"
            code = _EXPORT_ADMISSION_FALLBACK
        if code in _EXPORT_PHASE_CODES[phase]:
            self._observe_export_failure(
                code=code,
                phase=phase,
                correlation=delivery_correlation,
            )
        return CommandOwnerError(
            "export",
            code,
            _stable_export_message(code, phase),
            phase=phase,
        )

    def _caption_burn_in_error(
        self,
        program: object,
    ) -> CommandOwnerError | None:
        """Block a burn-in Export while the caption font is not reliable.

        Captions only participate when the frozen Program actually carries a
        main-Track caption layer, so a project without captions keeps its
        existing Export path unchanged.
        """

        captions = getattr(program, "captions", ()) or ()
        if not captions:
            return None
        readiness = evaluate_caption_burn_in(self._project)
        if readiness.ready:
            return None
        reason = readiness.reason
        if reason in (
            CaptionBurnInBlockReason.FONT_MISSING,
            CaptionBurnInBlockReason.GLYPH_MISSING,
            CaptionBurnInBlockReason.FONT_OBSERVER_UNAVAILABLE,
        ):
            code = ExportBackendErrorCode.CAPTION_FONT_UNAVAILABLE.value
        elif reason is CaptionBurnInBlockReason.EMPTY_TRACK:
            code = ExportBackendErrorCode.CAPTION_NO_CUES.value
        else:
            code = ExportBackendErrorCode.CAPTION_NO_MAIN_TRACK.value
        return CommandOwnerError(
            "export",
            code,
            _stable_export_message(code, "preflight"),
            phase="preflight",
        )

    def export_caption_sidecar(
        self,
        payload: CaptionSidecarCommandPayload,
    ) -> CommandOwnerError | None:
        """Publish one independent SRT file for the frozen main Track.

        The publication uses the shared atomic boundary of the Export owner and
        makes no cross-file atomic claim with the video. Nothing here mutates
        the Project, history or dirty.
        """

        self._ensure_open()
        if not isinstance(payload, CaptionSidecarCommandPayload):
            raise TypeError("payload must be a CaptionSidecarCommandPayload")
        try:
            plan = build_caption_sidecar_plan(
                self._project,
                job_id=f"caption-sidecar-{uuid4().hex}",
                project_revision=self._project_revision,
                target_path=payload.target_path,
                target_observation=payload.observation,
            )
            receipt = _publish_caption_sidecar(plan)
        except ExportBackendError as error:
            return CommandOwnerError(
                "export",
                error.code.value,
                _stable_export_message(error.code.value, "publish"),
                phase="publish",
                details=(("reason", str(error.details.get("reason", ""))),),
            )
        except (TypeError, ValueError) as error:
            return CommandOwnerError(
                "export",
                ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE.value,
                _stable_export_message(
                    ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE.value,
                    "publish",
                ),
                phase="publish",
                details=(("reason", type(error).__name__),),
            )
        self._last_sidecar_receipt = receipt
        return None

    def _observe_export_failure(
        self,
        *,
        code: str,
        phase: str,
        correlation: _ExportAdmissionCorrelation,
        exception: BaseException | None = None,
        late_discarded: bool = False,
        job: str | None = None,
    ) -> None:
        if self._closed and not late_discarded:
            return
        if exception is None and late_discarded:
            return
        observer = self._diagnostics_observer
        if exception is None:
            observe = getattr(
                observer,
                "_observe_export_preflight_or_plan_failure",
                None,
            )
            lifecycle = "failed" if phase == "delivery" else "blocked"
        else:
            observe = getattr(observer, "_observe_export_caught_exception", None)
            lifecycle = "terminal" if late_discarded else "failed"
        if not callable(observe):
            return
        observed_job = (
            job
            if job is not None
            else None
            if correlation.job == "-"
            else correlation.job
        )
        fields = {
            "source": "export",
            "category": _EXPORT_ADMISSION_CATEGORY,
            "code": code,
            "phase": phase,
            "lifecycle": lifecycle,
            "late_discarded": late_discarded,
            "origin": _EXPORT_ADMISSION_ORIGIN,
            "tab_id": correlation.tab_id,
            "session_id": correlation.session_id,
            "runtime_id": correlation.runtime_id,
            "runtime_generation": correlation.runtime_generation,
            "project_id": correlation.project_id,
            "project_revision": correlation.project_revision,
            "source_context_id": correlation.source_context_id,
            "source_context_revision": correlation.source_context_revision,
            "request_id": correlation.request_id,
            "request_revision": correlation.request_revision,
            "batch": None if correlation.batch == "-" else correlation.batch,
            "batch_revision": correlation.batch_revision,
            "subscription": (
                None
                if correlation.subscription == "-"
                else correlation.subscription
            ),
            "job": observed_job,
        }
        if exception is None:
            observe(**fields)
        else:
            fields["exception"] = exception
            observe(**fields)

    def _retire_backend_diagnostic_window(self) -> None:
        self._pending_backend_diagnostics.clear()
        self._backend_correlations.clear()
        self._backend_launch_handoff_job_id = None

    def _remember_backend_correlation(
        self,
        job_id: str,
        correlation: _ExportAdmissionCorrelation,
    ) -> None:
        self._backend_correlations.clear()
        self._backend_correlations[job_id] = (correlation, None)
        self._backend_launch_handoff_job_id = job_id
        self._pending_backend_diagnostics = {
            pending_job_id: pending
            for pending_job_id, pending in self._pending_backend_diagnostics.items()
            if pending_job_id == job_id
        }

    def _retire_backend_correlation(self, job_id: str) -> None:
        self._backend_correlations.pop(job_id, None)
        self._pending_backend_diagnostics.pop(job_id, None)
        if self._backend_launch_handoff_job_id == job_id:
            self._backend_launch_handoff_job_id = None

    def _is_backend_launch_handoff(self, job_id: str) -> bool:
        if self._closed:
            return False
        if self._backend_launch_handoff_job_id == job_id:
            return True
        request = self._coordinator.last_request
        return (
            self._last_admission_correlation is not None
            and request is not None
            and request.job_id == job_id
        )

    def _remember_pending_backend_diagnostic(
        self,
        job_id: str,
        pending: _PendingExportBackendDiagnostic,
    ) -> None:
        if job_id in self._pending_backend_diagnostics:
            return
        self._pending_backend_diagnostics.clear()
        self._pending_backend_diagnostics[job_id] = pending

    def _receive_backend_diagnostics(
        self,
        *,
        request: object,
        job_id: str,
        error: ExportBackendError | None,
        exception: BaseException | None,
        phase: ExportPhase,
        late_discarded: bool,
    ) -> None:
        if self._closed:
            return
        if (
            not isinstance(job_id, str)
            or not job_id
            or getattr(request, "job_id", None) != job_id
            or not isinstance(phase, ExportPhase)
            or type(late_discarded) is not bool
            or (error is None) == (exception is None)
        ):
            return
        if error is not None:
            if error.code is ExportBackendErrorCode.CANCELLED:
                self._retire_backend_correlation(job_id)
                return
            code = error.code.value
        else:
            code = _EXPORT_BACKEND_CAUGHT_CODE
        if late_discarded and error is not None:
            self._retire_backend_correlation(job_id)
            return
        entry = self._backend_correlations.get(job_id)
        lease_id = None if entry is None else entry[1]
        if entry is None:
            if late_discarded or not self._is_backend_launch_handoff(job_id):
                return
            self._remember_pending_backend_diagnostic(
                job_id,
                _PendingExportBackendDiagnostic(
                    code=code,
                    phase=phase,
                    late_discarded=late_discarded,
                    exception=exception,
                ),
            )
            return
        if lease_id is None:
            if late_discarded or not self._is_backend_launch_handoff(job_id):
                self._retire_backend_correlation(job_id)
                return
            self._remember_pending_backend_diagnostic(
                job_id,
                _PendingExportBackendDiagnostic(
                    code=code,
                    phase=phase,
                    late_discarded=late_discarded,
                    exception=exception,
                ),
            )
            return
        self._deliver_backend_diagnostic(
            correlation=entry[0],
            lease_id=lease_id,
            code=code,
            phase=phase,
            late_discarded=late_discarded,
            exception=exception,
        )
        if late_discarded or exception is not None:
            self._retire_backend_correlation(job_id)

    def _flush_pending_backend_diagnostics(self, job_id: str) -> None:
        pending = self._pending_backend_diagnostics.pop(job_id, None)
        if pending is None:
            return
        entry = self._backend_correlations.get(job_id)
        if entry is None or entry[1] is None:
            return
        if pending.late_discarded:
            self._retire_backend_correlation(job_id)
            return
        self._deliver_backend_diagnostic(
            correlation=entry[0],
            lease_id=entry[1],
            code=pending.code,
            phase=pending.phase,
            late_discarded=pending.late_discarded,
            exception=pending.exception,
        )
        if pending.exception is not None:
            self._retire_backend_correlation(job_id)

    def _deliver_backend_diagnostic(
        self,
        *,
        correlation: _ExportAdmissionCorrelation,
        lease_id: EntityId,
        code: str,
        phase: ExportPhase,
        late_discarded: bool,
        exception: BaseException | None,
    ) -> None:
        observer = self._diagnostics_observer
        if exception is None:
            observe = getattr(
                observer,
                "_observe_export_backend_failure",
                None,
            )
            lifecycle = "terminal" if late_discarded else "failed"
        else:
            observe = getattr(
                observer,
                "_observe_export_backend_caught_exception",
                None,
            )
            lifecycle = "terminal" if late_discarded else "failed"
        if not callable(observe):
            return
        fields = {
            "source": "export",
            "category": _EXPORT_BACKEND_CATEGORY,
            "code": code,
            "phase": phase.value,
            "lifecycle": lifecycle,
            "late_discarded": late_discarded,
            "origin": _EXPORT_BACKEND_ORIGIN,
            "tab_id": correlation.tab_id,
            "session_id": correlation.session_id,
            "runtime_id": correlation.runtime_id,
            "runtime_generation": correlation.runtime_generation,
            "project_id": correlation.project_id,
            "project_revision": correlation.project_revision,
            "source_context_id": correlation.source_context_id,
            "source_context_revision": correlation.source_context_revision,
            "request_id": correlation.request_id,
            "request_revision": correlation.request_revision,
            "job": correlation.job,
            "lease": lease_id,
        }
        if exception is not None:
            fields["exception"] = exception
        try:
            observe(**fields)
        except Exception:
            return

    @Slot(object)
    def _receive_batch(self, delivery: object) -> None:
        if not isinstance(delivery, MediaObservationBatchDelivery):
            self._batch_wait_error = CommandOwnerError(
                "export",
                "media_observation_invalid_delivery",
                "Media observation owner returned an invalid batch delivery",
                phase="preflight",
            )
            if self._batch_wait_loop is not None:
                self._batch_wait_loop.quit()
            return
        subscription = self._batch_subscription
        if subscription is None or delivery.subscription_id != subscription.subscription_id:
            return
        self._batch_delivery = delivery
        if self._batch_wait_loop is not None:
            self._batch_wait_loop.quit()

    def _invalidate_batch(self, *, stale: bool) -> None:
        subscription = self._batch_subscription
        if subscription is None:
            return
        error = CommandOwnerError(
            "export",
            "media_observation_stale" if stale else "media_observation_cancelled",
            "Media observation batch is no longer current",
            phase="preflight",
        )
        if self._batch_wait_loop is not None:
            self._batch_wait_error = error
            if stale:
                self._observation_owner.mark_batch_stale(subscription)
            else:
                self._observation_owner.cancel_batch(subscription)
            self._batch_wait_loop.quit()
            return
        self._batch_subscription = None
        if stale:
            self._observation_owner.mark_batch_stale(subscription)
        else:
            self._observation_owner.cancel_batch(subscription)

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
        if state.status in (ExportStatus.COMPLETED, ExportStatus.CANCELLED):
            self._retire_backend_diagnostic_window()
        elif (
            state.status is ExportStatus.ERROR
            and self._lease_id is None
            and state.job_id is not None
            and self._is_backend_launch_handoff(state.job_id)
        ):
            self._retire_backend_diagnostic_window()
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
        self._invalidate_batch(stale=False)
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
        self._retire_backend_diagnostic_window()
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
        publication = None
        if isinstance(receipt, ExportReceipt):
            publication = receipt.publication
        elif state.error is not None:
            publication = state.error.publication
        self._panel._product_project_task(
            self._binding_token,
            state=_panel_export_state(state),
            current_canvas_row=0,
            job_canvas_text=(f"当前工程：{current}" if request is None else job),
            receipt_output_size_bytes=(
                None if not isinstance(receipt, ExportReceipt) else receipt.output_size_bytes
            ),
            publication=publication,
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


def _require_job_id(state: ExportState) -> EntityId:
    if not isinstance(state.job_id, str) or not state.job_id.strip():
        raise RuntimeError("ExportState has no exact job identity")
    return state.job_id


def _target_authorization_error(
    observation: LocalFileObservation,
    *,
    phase: str,
) -> CommandOwnerError | None:
    """Fail closed when the confirmation cannot authorize publication."""
    issue = local_file_publication_issue(observation)
    if issue is None:
        if observation.existed and not observation.is_regular_file:
            return CommandOwnerError(
                "export",
                "export_target_invalid",
                "The Export target is not a regular file",
                phase=phase,
            )
        return None
    return CommandOwnerError(
        "export",
        "export_target_stale",
        "The confirmed Export target changed before the export could start",
        phase=phase,
        details=(("reason", issue.value),),
    )


def _coordinator_error(error: ExportCoordinatorError, phase: str) -> CommandOwnerError:
    return CommandOwnerError(
        "export",
        error.code.value,
        _EXPORT_COORDINATOR_STABLE_MESSAGES.get(
            error.code.value,
            "Export command could not be completed.",
        ),
        phase=phase,
    )


def _state_error(state: ExportState, phase: str) -> CommandOwnerError:
    error = state.error
    if not isinstance(error, ExportError):
        raise RuntimeError("Export ERROR state has no typed error")
    return CommandOwnerError(
        "export",
        error.code,
        _stable_export_message(error.code, error.phase),
        phase=phase,
        details=(),
    )


def _panel_export_state(state: ExportState) -> ExportState:
    error = state.error
    if not isinstance(error, ExportError):
        return state
    return replace(
        state,
        error=ExportError(
            code=error.code,
            message=_stable_export_message(error.code, error.phase),
            phase=error.phase,
            path=error.path,
            entity_id=error.entity_id,
            retryable=error.retryable,
            publication=error.publication,
        ),
    )


def _canvas_text(canvas: ProgramCanvas) -> str:
    ratio = canvas.pixel_aspect_ratio
    return (
        f"{canvas.width_pixels}×{canvas.height_pixels} "
        f"PAR {ratio.numerator}/{ratio.denominator}"
    )


def _preflight_error(result: object) -> tuple[str, str]:
    issues = getattr(result, "issues", ())
    if issues:
        code = getattr(issues[0], "code", None)
        code_value = str(getattr(code, "value", "export_preflight_blocked"))
        return code_value, _stable_export_message(code_value, "preflight")
    status = getattr(result, "status", None)
    code_value = str(getattr(status, "value", "export_preflight_blocked"))
    return (
        code_value,
        _stable_export_message(code_value, "preflight"),
    )


def _stable_export_message(code: str, phase: str) -> str:
    backend_message = _EXPORT_BACKEND_STABLE_MESSAGES.get(code)
    if backend_message is not None:
        return backend_message
    message = _EXPORT_STABLE_MESSAGES.get(code)
    if message is not None:
        return message
    if phase == "plan":
        return "Export program or plan is not valid."
    if phase == "delivery":
        return "Export media admission failed."
    if phase == "preflight":
        return "Export preflight is blocked."
    return _EXPORT_ADMISSION_FALLBACK_MESSAGE


__all__: list[str] = []
