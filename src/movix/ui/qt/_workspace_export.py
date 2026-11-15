from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from fractions import Fraction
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
    FrameRate,
    LocalFileObservation,
    ProgramCanvas,
    Project,
    Time,
    TimeRange,
)
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportBackendPort,
    ExportCoordinator,
    ExportCoordinatorError,
    ExportError,
    ExportPlanError,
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
    CaptionSidecarPlan,
    DeliveryCaptionPolicy,
    DeliveryFrozenRequest,
    DeliveryIssueCode,
    DeliveryPreset,
    DeliveryPresetLibrary,
    DeliveryPresetStore,
    DeliveryRange,
    DeliveryRangeScope,
    DeliverySettings,
    DeliverySummaryStore,
    DeliveryTargetKind,
    DeliveryTargetLayout,
    DeliveryTargetResult,
    DeliveryTargetState,
    DeliveryTask,
    DeliveryTaskOwner,
    DeliveryTaskState,
    DeliveryValidationError,
    evaluate_burn_in_blocker,
    build_delivery_report,
    evaluate_export_program_preflight,
    export_caption_sidecar as _publish_caption_sidecar,
    freeze_delivery_request,
    preview_delivery_request,
    local_file_publication_issue,
    observe_local_file,
    replace_delivery_targets,
    write_delivery_report,
)
from movix.app import CaptionSidecarCommandPayload
from movix.export.preflight import _export_result_issue_code
from movix.media import (
    CadenceProbeMode,
    MediaObservationBatchDelivery,
    MediaObservationBatchSubscription,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaObservationOwner,
)
from .export_panel import (
    ExportPanel,
    _DeliveryCallbacks,
    _caption_text,
    _preset_text,
    _purpose_text,
    _translate,
)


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
        "media_validation_pending",
        "media_validation_failed",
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
        "media_validation_pending": (
            "Export blocked: media verification is still running for this "
            "Asset."
        ),
        "media_validation_failed": (
            "Export blocked: media verification failed for this Asset; "
            "retry or relink it."
        ),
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
    ExportBackendErrorCode.SOURCE_EOF_EARLY.value: (
        "Export source media ended before the requested range."
    ),
    ExportBackendErrorCode.SOURCE_ATTRIBUTE_CHANGED.value: (
        "Export source media changed an unsupported stream attribute."
    ),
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
_DELIVERY_STABLE_MESSAGES = {
    DeliveryIssueCode.SETTINGS_UNSUPPORTED.value: (
        "Delivery blocked: the selected setting combination is not supported."
    ),
    DeliveryIssueCode.PRESET_UNKNOWN.value: (
        "Delivery blocked: the selected preset is not available."
    ),
    DeliveryIssueCode.PRESET_BUILTIN_READONLY.value: (
        "Delivery blocked: a built-in preset cannot be modified in place."
    ),
    DeliveryIssueCode.PRESET_NAME_CONFLICT.value: (
        "Delivery blocked: another preset already uses this name."
    ),
    DeliveryIssueCode.PRESET_UNSUPPORTED_SETTINGS.value: (
        "Delivery blocked: the settings are not a supported preset."
    ),
    DeliveryIssueCode.RANGE_REQUIRED.value: (
        "Delivery blocked: a Sequence In/Out is required."
    ),
    DeliveryIssueCode.RANGE_EMPTY.value: (
        "Delivery blocked: the delivery range is empty."
    ),
    DeliveryIssueCode.RANGE_REVERSED.value: (
        "Delivery blocked: the Sequence In/Out is reversed."
    ),
    DeliveryIssueCode.RANGE_OUT_OF_BOUNDS.value: (
        "Delivery blocked: the Sequence In/Out crosses the program end."
    ),
    DeliveryIssueCode.RANGE_PROGRAM_MISMATCH.value: (
        "Delivery blocked: the frozen range no longer matches the program."
    ),
    DeliveryIssueCode.CAPTION_TRACK_REQUIRED.value: (
        "Delivery blocked: select a main Caption Track first."
    ),
    DeliveryIssueCode.CAPTION_TRACK_EMPTY.value: (
        "Delivery blocked: the main Caption Track has no cues."
    ),
    DeliveryIssueCode.CAPTION_FONT_UNAVAILABLE.value: (
        "Delivery blocked: the caption font or glyph coverage is not reliable."
    ),
    DeliveryIssueCode.CAPTION_RANGE_EMPTY.value: (
        "Delivery blocked: the frozen range covers no caption cue."
    ),
    DeliveryIssueCode.TARGET_INVALID.value: (
        "Delivery blocked: a target file path is not valid."
    ),
    DeliveryIssueCode.TARGET_UNOBSERVED.value: (
        "Delivery blocked: every target must be observed before freezing."
    ),
    DeliveryIssueCode.TARGET_STALE.value: (
        "Delivery blocked: a target changed after its confirmation."
    ),
    DeliveryIssueCode.TARGET_CONFLICT.value: (
        "Delivery blocked: a target collides with another file or the media."
    ),
    DeliveryIssueCode.PROGRAM_MISMATCH.value: (
        "Delivery blocked: the frozen program does not match the Project."
    ),
    DeliveryIssueCode.TASK_UNAVAILABLE.value: (
        "Delivery blocked: the task is no longer available."
    ),
    DeliveryIssueCode.TASK_STATE_INVALID.value: (
        "Delivery blocked: the task state does not allow this action."
    ),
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
    sidecar = Signal(object)


@dataclass(frozen=True, slots=True)
class _SidecarOutcome:
    task_id: str
    receipt: object | None
    error: object | None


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
        delivery_owner: DeliveryTaskOwner | None = None,
        preset_library: DeliveryPresetLibrary | None = None,
        preset_store: DeliveryPresetStore | None = None,
        delivery_actions: object | None = None,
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
        self._delivery_owner = (
            DeliveryTaskOwner()
            if delivery_owner is None
            else delivery_owner
        )
        if not isinstance(self._delivery_owner, DeliveryTaskOwner):
            raise TypeError("delivery_owner must be a DeliveryTaskOwner")
        self._delivery_actions = delivery_actions
        self._preset_store = (
            DeliveryPresetStore()
            if preset_store is None
            else preset_store
        )
        if preset_library is None:
            self._preset_library = DeliveryPresetLibrary(
                self._preset_store.load()
            )
        elif not isinstance(preset_library, DeliveryPresetLibrary):
            raise TypeError("preset_library must be a DeliveryPresetLibrary")
        else:
            self._preset_library = preset_library
        self._current_task_id: str | None = None
        self._settled_task_ids: set[str] = set()
        self._sidecar_submitted: set[str] = set()
        self._prepared_sidecars: dict[str, CaptionSidecarPlan] = {}
        self._sidecar_executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="movix-delivery-sidecar",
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
        self._signals.sidecar.connect(
            self._receive_sidecar,
            Qt.ConnectionType.QueuedConnection,
        )
        self._timer = QTimer(self)
        self._timer.setInterval(poll_interval_ms)
        self._timer.timeout.connect(self.pump)
        panel._product_bind(
            self._binding_token,
            self._preset_library.presets,
            self._delivery_callbacks(),
        )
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
        """Project the whole delivery task, not only the video coordinator.

        The SRT publication is part of the same task: while it runs the task is
        still active, cancellation stays available and no terminal output is
        advertised.
        """

        task = self.current_delivery_task()
        if task is not None:
            if task.state is DeliveryTaskState.QUEUED:
                return self._empty_export_observation()
            if not task.state.is_terminal:
                return ExportCommandObservation(
                    self._tab_id,
                    self._session_id,
                    self._runtime_id,
                    self._runtime_generation,
                    task.task_id,
                    task.state is not DeliveryTaskState.CANCELLING,
                    None,
                    None,
                )
            if task.state in (
                DeliveryTaskState.SUCCEEDED,
                DeliveryTaskState.PARTIALLY_SUCCEEDED,
            ):
                video = next(
                    (
                        target
                        for target in task.published_targets
                        if target.kind is DeliveryTargetKind.VIDEO
                    ),
                    None,
                )
                return ExportCommandObservation(
                    self._tab_id,
                    self._session_id,
                    self._runtime_id,
                    self._runtime_generation,
                    None,
                    False,
                    None,
                    None if video is None else video.path,
                )
            if task.state in (
                DeliveryTaskState.FAILED,
                DeliveryTaskState.CANCELLED,
            ) and task.is_retryable:
                return ExportCommandObservation(
                    self._tab_id,
                    self._session_id,
                    self._runtime_id,
                    self._runtime_generation,
                    None,
                    False,
                    task.task_id,
                    None,
                )
            return self._empty_export_observation()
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
        return self._empty_export_observation()

    def _empty_export_observation(self) -> ExportCommandObservation:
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

        task = self._retryable_task()
        if task is None or task.request.video_target_path is None:
            return None
        return Path(task.request.video_target_path)

    def start_export(
        self, payload: ExportStartCommandPayload
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        """Freeze the visible delivery draft and start it immediately."""

        self._ensure_open()
        if not self._coordinator.has_active_job:
            self._retire_backend_diagnostic_window()
        if payload.observation is None:
            self._last_admission_correlation = None
            error = CommandOwnerError(
                "export",
                "export_target_unobservable",
                "The Export target could not be observed",
                phase="start",
                details=(("path", str(payload.target)),),
            )
            self._project_delivery_blocker(error)
            return (self.observe_export(), None, error)
        authorization = self._authorize_payload(payload, "start")
        if authorization is not None:
            self._last_admission_correlation = None
            self._project_delivery_blocker(authorization)
            return (self.observe_export(), None, authorization)
        frozen = self._freeze_request(payload, phase="start")
        if isinstance(frozen, CommandOwnerError):
            self._project_delivery_blocker(frozen)
            return (self.observe_export(), None, frozen)
        task = self._delivery_owner.enqueue(frozen)
        return self._launch_frozen_task(task, phase="start")

    @staticmethod
    def _authorize_payload(
        payload: ExportStartCommandPayload,
        phase: str,
    ) -> CommandOwnerError | None:
        authorization = _target_authorization_error(
            payload.observation,
            phase=phase,
        )
        if authorization is None and payload.sidecar_observation is not None:
            authorization = _target_authorization_error(
                payload.sidecar_observation,
                phase=phase,
            )
        return authorization

    def enqueue_export(
        self, payload: ExportStartCommandPayload
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        """Freeze one delivery into the current session queue only."""

        self._ensure_open()
        if payload.observation is None:
            error = CommandOwnerError(
                "export",
                "export_target_unobservable",
                "The Export target could not be observed",
                phase="enqueue",
                details=(("path", str(payload.target)),),
            )
            self._project_delivery_blocker(error)
            return (self.observe_export(), None, error)
        authorization = self._authorize_payload(payload, "enqueue")
        if authorization is not None:
            self._last_admission_correlation = None
            self._project_delivery_blocker(authorization)
            return (self.observe_export(), None, authorization)
        frozen = self._freeze_request(payload, phase="enqueue")
        if isinstance(frozen, CommandOwnerError):
            self._project_delivery_blocker(frozen)
            return (self.observe_export(), None, frozen)
        task = self._delivery_owner.enqueue(frozen)
        self._current_task_id = task.task_id
        self.pump_delivery()
        self._notify_delivery_queue_changed()
        return (self.observe_export(), task.task_id, None)

    def start_frozen_task(
        self, task_id: str
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        """Start one already-frozen queued task (the Workspace driver)."""

        self._ensure_open()
        task = self._delivery_owner.task(task_id)
        if task is None or task.state is not DeliveryTaskState.QUEUED:
            error = CommandOwnerError(
                "export",
                "delivery_task_unavailable",
                "The queued delivery task is no longer available",
                phase="start",
                details=(("task_id", task_id),),
            )
            self._project_delivery_blocker(error)
            return (self.observe_export(), None, error)
        # The Workspace already owns the app-wide slot for this task, so the
        # revalidation below is real preflight work: the queue must not keep
        # calling it "queued" while it holds the only active export slot.
        task = self._delivery_owner.mark_preflight(task.task_id)
        revalidated = self._revalidate_frozen(task.request, "start")
        if revalidated is not None:
            self._fail_task_synchronously(task, revalidated)
            return (self.observe_export(), None, revalidated)
        return self._launch_frozen_task(task, phase="start")

    def cancel_export(
        self,
    ) -> tuple[ExportCommandObservation, EntityId, CommandOwnerError | None]:
        """Request cooperative cancellation for the whole delivery task.

        A video job is cancelled through the coordinator. While the SRT is
        already publishing there is nothing left to interrupt safely, so the
        task stays cancelling until that real publication returns; a file that
        was actually published is never reported as revoked.
        """

        self._ensure_open()
        task = self.current_delivery_task()
        if task is None or task.state.is_terminal:
            return (self.observe_export(), "", None)
        self._task_cancel_requested = True
        self._delivery_owner.mark_cancelling(task.task_id)
        if self._coordinator.has_active_job:
            self._coordinator.cancel()
        self.pump()
        return (self.observe_export(), task.task_id, None)

    def retry_export(
        self,
        payload: ExportStartCommandPayload | None,
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        """Retry the same frozen request and target as a new task."""

        self._ensure_open()
        if not self._coordinator.has_active_job:
            self._retire_backend_diagnostic_window()
        task = self._retryable_task()
        if task is None:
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
        request = task.request
        if payload is not None and str(payload.target) != request.video_target_path:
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
        if payload is not None and payload.observation is None:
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
        try:
            video_observation = (
                payload.observation
                if payload is not None
                else observe_local_file(request.video_target_path)
            )
            sidecar_observation = None
            if request.sidecar_target_path is not None:
                sidecar_observation = (
                    payload.sidecar_observation
                    if payload is not None
                    else observe_local_file(request.sidecar_target_path)
                )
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
                    details=(("path", request.video_target_path),),
                ),
            )
        revalidated = self._revalidate_frozen(task.request, "retry")
        if revalidated is not None:
            self._project_delivery_blocker(revalidated)
            return (self.observe_export(), None, revalidated)
        try:
            new_task = self._delivery_owner.retry(
                task.task_id,
                video_target_observation=video_observation,
                sidecar_target_observation=sidecar_observation,
            )
        except DeliveryValidationError as error:
            self._last_admission_correlation = None
            typed = _delivery_command_error(error, "retry")
            self._project_delivery_blocker(typed)
            return (self.observe_export(), None, typed)
        return self._launch_frozen_task(new_task, phase="retry")

    # ------------------------------------------------------------------
    # Delivery queue and preset lifecycle
    # ------------------------------------------------------------------
    @property
    def delivery_owner(self) -> DeliveryTaskOwner:
        return self._delivery_owner

    @property
    def preset_library(self) -> DeliveryPresetLibrary:
        return self._preset_library

    def current_delivery_task(self) -> DeliveryTask | None:
        task_id = self._current_task_id
        return None if task_id is None else self._delivery_owner.task(task_id)

    def _delivery_callbacks(self) -> _DeliveryCallbacks:
        return _DeliveryCallbacks(
            check=self.check_delivery,
            enqueue=self._enqueue_from_panel,
            quick_export=self._quick_export_from_panel,
            retry_task=self._retry_task_from_panel,
            reexport_task=self._reexport_from_panel,
            remove_queued=self._remove_queued_from_panel,
            move_queued=self._move_queued_from_panel,
            save_report=self._save_report_from_panel,
            clear_recent=self._clear_recent_from_panel,
            save_preset=self._save_preset_from_panel,
            delete_preset=self._delete_preset_from_panel,
            restore_preset=self._restore_preset_from_panel,
            set_scheduling_paused=self._set_scheduling_paused_from_panel,
            redeliver_failed=self._redeliver_from_panel,
        )

    def _notify_delivery_queue_changed(self) -> None:
        actions = self._delivery_actions
        notify = getattr(actions, "delivery_queue_changed", None)
        if callable(notify):
            notify()

    def _delivery_presets(self) -> tuple[DeliveryPreset, ...]:
        return self._preset_library.presets

    def expected_sidecar_path(self, video_path: str) -> str | None:
        """Return the sidecar a delivery draft would publish next to a video."""

        draft = self._panel.delivery_draft()
        if not draft.settings.delivers_sidecar:
            return None
        layout = DeliveryTargetLayout(
            str(Path(video_path).parent),
            Path(video_path).stem,
        )
        return layout.sidecar_path

    def check_delivery(self) -> CommandOwnerError | None:
        """Evaluate the visible draft without creating a task or file.

        A burn-in font problem blocks only the video target when the same
        request also delivers an SRT sidecar, so it is reported as a target
        blocker while the request itself stays startable.
        """

        self._ensure_open()
        draft = self._panel.delivery_draft()
        error, target_blocker = self._evaluate_draft(draft)
        lines: list[str] = []
        if error is not None:
            lines.append(error.message)
        if target_blocker is not None:
            lines.append(
                _stable_export_message(target_blocker, "preflight")
            )
        self._panel._product_delivery_summary(
            self._binding_token,
            summary_text=self._draft_summary_text(draft),
            blocker_text="\n".join(lines),
        )
        return error

    def _evaluate_draft(
        self,
        draft,
    ) -> tuple[CommandOwnerError | None, str | None]:
        project = self._project
        rate = project.sequence.program_settings.edit_rate
        try:
            resolved = draft.requested_range.resolve(
                rate,
                project.timeline.duration,
            )
        except DeliveryValidationError as error:
            return _delivery_command_error(error, "check"), None
        timeline_range = (
            None if draft.requested_range.is_full else resolved
        )
        admission = self._preflight(
            project,
            self._project_revision,
            f"delivery-check-{self._runtime_id}-{uuid4().hex}",
            None,
            timeline_range=timeline_range,
        )
        if isinstance(admission, CommandOwnerError):
            return admission, None
        layout = self._draft_layout()
        try:
            preview = preview_delivery_request(
                project=project,
                program=admission,
                settings=draft.settings,
                preset=draft.preset,
                requested_range=draft.requested_range,
                layout=layout,
                lut_library=self._coordinator._lut_library,
            )
        except DeliveryValidationError as error:
            return _delivery_command_error(error, "check"), None
        except ExportPlanError as error:
            return (
                CommandOwnerError(
                    "export",
                    error.code.value,
                    _stable_export_message(error.code.value, "plan"),
                    phase="plan",
                ),
                None,
            )
        except ExportBackendError as error:
            return (
                CommandOwnerError(
                    "export",
                    error.code.value,
                    _stable_export_message(error.code.value, "check"),
                    phase="check",
                ),
                None,
            )
        return None, preview.burn_in_blocked_code

    def _project_is_dirty(self) -> bool:
        try:
            observation = self._session.observe()
        except Exception:
            return False
        state = getattr(observation, "state", None)
        return bool(getattr(state, "is_dirty", False))

    def _draft_layout(self) -> DeliveryTargetLayout:
        video = self._panel.video_target_path
        if video is None:
            fallback = self._project_path
            if fallback.suffix.lower() != ".mp4":
                fallback = fallback.with_suffix(".mp4")
            video = str(fallback)
        return DeliveryTargetLayout(str(Path(video).parent), Path(video).stem)

    def _draft_summary_text(self, draft) -> str:
        from PySide6.QtCore import QCoreApplication

        def translate(text: str) -> str:
            return QCoreApplication.translate("ExportPanel", text)

        project = self._project
        rate = project.sequence.program_settings.edit_rate
        canvas = project.sequence.program_settings.canvas
        end_frame = _frame_index(project.timeline.duration, rate)
        range_text = (
            translate("Full Sequence")
            if draft.requested_range.is_full
            else (
                f"{translate('Sequence In/Out')}: "
                f"{draft.requested_range.start_frame}–"
                f"{draft.requested_range.end_frame}"
            )
        )
        target = self._panel.video_target_path
        names = (
            []
            if target is None
            else [
                Path(target).name,
                *(
                    [f"{Path(target).stem}.srt"]
                    if draft.settings.delivers_sidecar
                    else []
                ),
            ]
        )
        lines = [
            f"{translate('Project')}: {project.name} "
            f"({translate('dirty') if self._project_is_dirty() else translate('saved')}"
            f", {translate('revision')} {self._project_revision})",
            f"{translate('Sequence')}: {project.sequence.id}",
            f"{translate('Canvas')}: {canvas.width_pixels}×"
            f"{canvas.height_pixels}, {translate('edit rate')} "
            f"{rate.numerator}/{rate.denominator}, "
            f"{translate('program end')} {end_frame}",
            f"{translate('Range')}: {range_text}",
            f"{translate('Purpose')}: {_purpose_text(draft.preset.purpose)}",
            f"{translate('Preset')}: {_preset_text(draft.preset)}",
            f"{translate('Captions')}: {_caption_text(draft.settings.captions)}",
            f"{translate('Targets')}: "
            + (", ".join(names) if names else translate("not chosen")),
        ]
        return "\n".join(lines)

    def _project_delivery_blocker(self, error: CommandOwnerError) -> None:
        draft = self._panel.delivery_draft()
        self._panel._product_delivery_summary(
            self._binding_token,
            summary_text=self._draft_summary_text(draft),
            blocker_text=error.message,
        )

    def _freeze_request(
        self,
        payload: ExportStartCommandPayload,
        *,
        phase: str,
    ) -> DeliveryFrozenRequest | CommandOwnerError:
        draft = self._panel.delivery_draft()
        project = self._project
        rate = project.sequence.program_settings.edit_rate
        try:
            resolved = draft.requested_range.resolve(
                rate,
                project.timeline.duration,
            )
        except DeliveryValidationError as error:
            return _delivery_command_error(error, phase)
        timeline_range = (
            None if draft.requested_range.is_full else resolved
        )
        admission = self._preflight(
            project,
            self._project_revision,
            f"export-{self._runtime_id}-{self._project_revision}",
            None,
            timeline_range=timeline_range,
        )
        if isinstance(admission, CommandOwnerError):
            return admission
        layout = DeliveryTargetLayout(
            str(Path(payload.target).parent),
            Path(payload.target).stem,
        )
        try:
            context = self._session._observe_source_context()
        except Exception as error:
            return CommandOwnerError(
                "export",
                "media_observation_unavailable",
                "Export source context is unavailable.",
                phase="freeze",
                details=(("reason", type(error).__name__),),
            )
        try:
            return freeze_delivery_request(
                project=project,
                program=admission,
                settings=draft.settings,
                preset=draft.preset,
                requested_range=draft.requested_range,
                layout=layout,
                video_target_observation=payload.observation,
                sidecar_target_observation=payload.sidecar_observation,
                tab_id=self._tab_id,
                session_id=self._session_id,
                runtime_id=self._runtime_id,
                runtime_generation=self._runtime_generation,
                project_revision=self._project_revision,
                project_name=project.name,
                project_dirty=self._project_is_dirty(),
                project_path=str(self._project_path),
                source_context_id=context.source_context_id,
                source_context_revision=context.source_context_revision,
                lut_library=self._coordinator._lut_library,
            )
        except DeliveryValidationError as error:
            return _delivery_command_error(error, phase)
        except ExportPlanError as error:
            return CommandOwnerError(
                "export",
                error.code.value,
                _stable_export_message(error.code.value, "plan"),
                phase="plan",
            )
        except ExportBackendError as error:
            return CommandOwnerError(
                "export",
                error.code.value,
                _stable_export_message(error.code.value, phase),
                phase=phase,
            )

    def _revalidate_frozen(
        self,
        request: DeliveryFrozenRequest,
        phase: str,
    ) -> CommandOwnerError | None:
        """Re-prove the frozen request's media and capability facts."""

        if not request.requests_video:
            # A sidecar-only recovery consumes no media, so the frozen Program
            # admission is not re-run; the exact SRT target is checked when the
            # publication starts.
            return None
        timeline_range = (
            None
            if request.requested_range.start == Time.zero()
            and request.requested_range.end == request.summary.program_end
            else request.requested_range
        )
        admission = self._preflight(
            request.project,
            request.project_revision,
            f"export-revalidate-{self._runtime_id}-{uuid4().hex}",
            (
                request.source_context_id,
                request.source_context_revision,
            ),
            timeline_range=timeline_range,
        )
        if isinstance(admission, CommandOwnerError):
            return admission
        if admission != request.program:
            return CommandOwnerError(
                "export",
                "delivery_program_changed",
                "The frozen delivery program no longer matches fresh "
                "preflight.",
                phase=phase,
            )
        return None

    def _launch_frozen_task(
        self,
        task: DeliveryTask,
        *,
        phase: str,
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]:
        """Start the executable targets of one frozen task.

        The video and the SRT sidecar are admitted independently: a stale video
        target or an unreliable burn-in font fails only that output, while a
        validated SRT sidecar is still published. Only request-level problems
        (settings, range, program, caption track identity, target collisions)
        are refused before a task exists.
        """

        request = task.request
        self._current_task_id = task.task_id
        self._task_cancel_requested = False
        self._job_project = request.project
        self._job_project_revision = request.project_revision
        self._job_source_context = (
            request.source_context_id,
            request.source_context_revision,
        )
        self._job_program = request.program
        self._delivery_owner.mark_preflight(task.task_id)
        first_error: CommandOwnerError | None = None
        if request.requests_video:
            # Burn-in readiness is an environment observation, not frozen
            # request content: a font that became available again must allow a
            # redelivery of the same frozen video target.
            blocked = evaluate_burn_in_blocker(
                request.project,
                request.settings,
            )
            if blocked is not None:
                self._record_failed_target(
                    task,
                    DeliveryTargetKind.VIDEO,
                    code=blocked,
                )
                first_error = _delivery_target_error(
                    blocked,
                    request.video_target_path,
                    phase,
                )
            else:
                authorization = _target_authorization_error(
                    request.video_target_observation,
                    phase=phase,
                )
                if authorization is not None:
                    self._record_failed_target(
                        task,
                        DeliveryTargetKind.VIDEO,
                        code=authorization.code,
                        details=authorization.details,
                    )
                    first_error = authorization
                else:
                    self._delivery_owner.mark_preparing(task.task_id)
                    self._prepare_delivery_outputs(task)
                    try:
                        state = self._coordinator.start(
                            program=request.program,
                            target_path=request.video_target_path,
                            target_observation=request.video_target_observation,
                            plan=request.plan,
                            job_id=task.task_id,
                        )
                    except ExportCoordinatorError as error:
                        self._last_admission_correlation = None
                        typed = _coordinator_error(error, phase)
                        self._record_failed_target(
                            task,
                            DeliveryTargetKind.VIDEO,
                            code=typed.code,
                        )
                        first_error = typed
                    else:
                        self._project_panel(state)
                        if (
                            state.status is ExportStatus.ERROR
                            and self._coordinator.last_request is None
                        ):
                            typed = _state_error(state, phase)
                            self._last_admission_correlation = None
                            self._record_failed_target(
                                task,
                                DeliveryTargetKind.VIDEO,
                                code=typed.code,
                            )
                            first_error = typed
                        else:
                            correlation = self._last_admission_correlation
                            if correlation is not None:
                                self._remember_backend_correlation(
                                    state.job_id,
                                    replace(correlation, job=state.job_id),
                                )
                            self._last_admission_correlation = None
                            self.pump_delivery()
                            if state.status in _ACTIVE_EXPORT_STATUSES:
                                self._timer.start()
                            self._notify_delivery_queue_changed()
                            return (
                                self.observe_export(),
                                _require_job_id(state),
                                None,
                            )
        current = self._delivery_owner.task(task.task_id)
        if current is not None and not current.state.is_terminal:
            # The video could not start; an independent sidecar may still run.
            self._delivery_owner.mark_preparing(task.task_id)
            self._prepare_delivery_outputs(task)
            self._advance_delivery(current)
            self.pump_delivery()
            self._notify_delivery_queue_changed()
            current = self._delivery_owner.task(task.task_id)
            if current is not None and not current.state.is_terminal:
                self._timer.start()
                return (self.observe_export(), task.task_id, None)
        error = first_error or CommandOwnerError(
            "export",
            "delivery_task_unavailable",
            "No delivery target could start",
            phase=phase,
        )
        self.pump_delivery()
        self._notify_delivery_queue_changed()
        return (self.observe_export(), None, error)

    def _record_failed_target(
        self,
        task: DeliveryTask,
        kind: DeliveryTargetKind,
        *,
        code: str,
        cancelled: bool = False,
        details: tuple[tuple[str, str], ...] = (),
    ) -> None:
        path = (
            task.request.video_target_path
            if kind is DeliveryTargetKind.VIDEO
            else task.request.sidecar_target_path
        )
        if path is None:
            return
        self._delivery_owner.record_target_result(
            task.task_id,
            DeliveryTargetResult(
                kind,
                path,
                (
                    DeliveryTargetState.CANCELLED
                    if cancelled
                    else DeliveryTargetState.FAILED
                ),
                error_code=code,
                error_details=details,
            ),
        )

    def _retryable_task(self) -> DeliveryTask | None:
        task = self.current_delivery_task()
        if task is not None and task.is_retryable:
            return task
        for candidate in self._delivery_owner.tasks():
            if (
                candidate.request.runtime_id == self._runtime_id
                and candidate.is_retryable
            ):
                return candidate
        return None

    def _enqueue_from_panel(self) -> None:
        actions = self._delivery_actions
        enqueue = getattr(actions, "enqueue_delivery", None)
        if callable(enqueue):
            enqueue()
            return
        payload, error = self._panel_payload(allow_existing=False)
        if error is not None:
            self._project_delivery_blocker(error)
            return
        assert payload is not None
        _, _task_id, owner_error = self.enqueue_export(payload)
        if owner_error is not None:
            self._project_delivery_blocker(owner_error)

    def _quick_export_from_panel(self) -> None:
        actions = self._delivery_actions
        quick = getattr(actions, "quick_export_delivery", None)
        if callable(quick):
            quick()
            return
        payload, error = self._panel_payload(allow_existing=False)
        if error is not None:
            self._project_delivery_blocker(error)
            return
        assert payload is not None
        _, task_id, owner_error = self.enqueue_export(payload)
        if owner_error is None and task_id is not None:
            self._notify_delivery_queue_changed()

    def _panel_payload(
        self,
        *,
        allow_existing: bool,
        target_path: str | None = None,
    ) -> tuple[ExportStartCommandPayload | None, CommandOwnerError | None]:
        path = target_path if target_path is not None else self._panel.video_target_path
        if path is None:
            return None, CommandOwnerError(
                "export",
                "delivery_target_unobserved",
                "Choose a delivery target file first.",
                phase="freeze",
            )
        try:
            observation = observe_local_file(path)
        except ExportTargetObservationError:
            return None, CommandOwnerError(
                "export",
                "export_target_unobservable",
                "The Export target could not be observed",
                phase="freeze",
                details=(("path", path),),
            )
        if observation.existed and not allow_existing:
            return None, CommandOwnerError(
                "export",
                "export_target_exists",
                "The confirmed delivery target already exists; "
                "use Start export to confirm the overwrite.",
                phase="freeze",
                details=(("path", path),),
            )
        sidecar_observation = None
        sidecar_path = self.expected_sidecar_path(path)
        if sidecar_path is not None:
            try:
                sidecar_observation = observe_local_file(sidecar_path)
            except ExportTargetObservationError:
                return None, CommandOwnerError(
                    "export",
                    "export_target_unobservable",
                    "The Export target could not be observed",
                    phase="freeze",
                    details=(("path", sidecar_path),),
                )
            if sidecar_observation.existed and not allow_existing:
                return None, CommandOwnerError(
                    "export",
                    "export_target_exists",
                    "The confirmed delivery target already exists; "
                    "use Start export to confirm the overwrite.",
                    phase="freeze",
                    details=(("path", sidecar_path),),
                )
        return (
            ExportStartCommandPayload(
                observation,
                sidecar_observation=sidecar_observation,
            ),
            None,
        )

    def _retry_task_from_panel(self, task_id: str) -> None:
        task = self._delivery_owner.task(task_id)
        if task is None:
            return
        try:
            video = observe_local_file(task.request.video_target_path)
            sidecar = (
                None
                if task.request.sidecar_target_path is None
                else observe_local_file(task.request.sidecar_target_path)
            )
        except ExportTargetObservationError:
            self._project_delivery_blocker(
                CommandOwnerError(
                    "export",
                    "export_target_unobservable",
                    "The Export target could not be observed",
                    phase="retry",
                )
            )
            return
        try:
            new_task = self._delivery_owner.retry(
                task_id,
                video_target_observation=video,
                sidecar_target_observation=sidecar,
            )
        except DeliveryValidationError as error:
            self._project_delivery_blocker(
                _delivery_command_error(error, "retry")
            )
            return
        self.pump_delivery()
        self._notify_delivery_queue_changed()
        self._panel._product_delivery_task_status(
            self._binding_token,
            state=new_task.state,
            detail_text="",
            current_task_id=self._current_task_id,
        )

    def _redeliver_from_panel(self, task_id: str) -> None:
        actions = self._delivery_actions
        choose = getattr(
            actions,
            "choose_delivery_redelivery_targets",
            None,
        )
        if callable(choose):
            choose(task_id)

    def redeliver_failed_targets(
        self,
        task_id: str,
        *,
        layout: DeliveryTargetLayout,
        video_target_observation: LocalFileObservation | None = None,
        sidecar_target_observation: LocalFileObservation | None = None,
    ) -> CommandOwnerError | None:
        """Recover only a partial delivery's failed outputs as a new task."""

        task = self._delivery_owner.task(task_id)
        if task is None:
            return CommandOwnerError(
                "export",
                "delivery_task_unavailable",
                "The delivery task is no longer available",
                phase="redeliver",
            )
        try:
            new_task = self._delivery_owner.redeliver_failed_targets(
                task_id,
                layout=layout,
                video_target_observation=video_target_observation,
                sidecar_target_observation=sidecar_target_observation,
            )
        except DeliveryValidationError as error:
            typed = _delivery_command_error(error, "redeliver")
            self._project_delivery_blocker(typed)
            return typed
        self._current_task_id = new_task.task_id
        self.pump_delivery()
        self._notify_delivery_queue_changed()
        return None

    def _reexport_from_panel(self, task_id: str) -> None:
        actions = self._delivery_actions
        choose = getattr(actions, "choose_delivery_reexport_target", None)
        if callable(choose):
            choose(task_id)

    def _save_report_from_panel(self, task_id: str) -> None:
        actions = self._delivery_actions
        save = getattr(actions, "save_delivery_report", None)
        if callable(save):
            save(task_id)

    def _remove_queued_from_panel(self, task_id: str) -> None:
        try:
            self._delivery_owner.remove_queued(task_id)
        except DeliveryValidationError as error:
            self._project_delivery_blocker(
                _delivery_command_error(error, "queue")
            )
            return
        self.pump_delivery()
        self._notify_delivery_queue_changed()

    def _move_queued_from_panel(self, task_id: str, offset: int) -> None:
        try:
            self._delivery_owner.move_queued(task_id, offset)
        except DeliveryValidationError as error:
            self._project_delivery_blocker(
                _delivery_command_error(error, "queue")
            )
            return
        self.pump_delivery()
        self._notify_delivery_queue_changed()

    def _clear_recent_from_panel(self) -> None:
        self._delivery_owner.clear_recent_summaries()
        self.pump_delivery()
        self._notify_delivery_queue_changed()

    def _save_preset_from_panel(self, name: str) -> None:
        draft = self._panel.delivery_draft()
        name = "" if not isinstance(name, str) else name.strip()
        if not name:
            self._project_delivery_blocker(
                CommandOwnerError(
                    "export",
                    "delivery_preset_name_conflict",
                    "A preset name is required.",
                    phase="preset",
                )
            )
            return
        preset = DeliveryPreset(
            preset_id=f"user.delivery.{uuid4().hex}",
            name=name,
            purpose=draft.preset.purpose,
            settings=draft.settings,
            builtin=False,
        )
        try:
            self._preset_library.save_user(preset)
            self._preset_store.save(self._preset_library.user_presets)
        except DeliveryValidationError as error:
            self._project_delivery_blocker(
                _delivery_command_error(error, "preset")
            )
            return
        self._panel._product_delivery_presets(
            self._binding_token,
            self._delivery_presets(),
        )
        self._panel._product_select_preset(
            self._binding_token,
            preset.preset_id,
        )

    def _delete_preset_from_panel(self, preset_id: str) -> None:
        try:
            self._preset_library.delete_user(preset_id)
            self._preset_store.save(self._preset_library.user_presets)
        except DeliveryValidationError as error:
            self._project_delivery_blocker(
                _delivery_command_error(error, "preset")
            )
            return
        self._panel._product_delivery_presets(
            self._binding_token,
            self._delivery_presets(),
        )

    def _restore_preset_from_panel(self) -> None:
        self._panel._product_restore_defaults(self._binding_token)

    def _set_scheduling_paused_from_panel(self, paused: bool) -> None:
        self._delivery_owner.set_scheduling_paused(bool(paused))
        self.pump_delivery()
        self._notify_delivery_queue_changed()

    def save_delivery_report(self, task_id: str, path: Path) -> str | None:
        """Write the complete report for one terminal task; returns an error."""

        task = self._delivery_owner.task(task_id)
        if task is None or not task.state.is_terminal:
            return _translate(
                "A complete report requires a terminal delivery task."
            )
        report = build_delivery_report(
            task,
            provider_id=LIBX264_REFERENCE_V1.provider_id.value,
            profile_id=(
                f"{STANDARD_H264_SDR_V2.profile_family.value}."
                f"{STANDARD_H264_SDR_V2.profile_revision}"
            ),
        )
        try:
            write_delivery_report(path, report)
        except (OSError, ValueError) as error:
            return _translate(
                "The report could not be saved: %1"
            ).replace("%1", str(error))
        return None

    def reexport_to_new_target(
        self,
        task_id: str,
        *,
        layout: DeliveryTargetLayout,
        video_target_observation: LocalFileObservation | None,
        sidecar_target_observation: LocalFileObservation | None = None,
    ) -> CommandOwnerError | None:
        task = self._delivery_owner.task(task_id)
        if task is None:
            return CommandOwnerError(
                "export",
                "delivery_task_unavailable",
                "The delivery task is no longer available",
                phase="reexport",
            )
        try:
            self._delivery_owner.reexport_to_new_target(
                task_id,
                layout=layout,
                video_target_observation=video_target_observation,
                sidecar_target_observation=sidecar_target_observation,
            )
        except DeliveryValidationError as error:
            typed = _delivery_command_error(error, "reexport")
            self._project_delivery_blocker(typed)
            return typed
        self.pump_delivery()
        self._notify_delivery_queue_changed()
        return None

    def mark_delivery_tasks_stale(self, reason: str) -> None:
        for task in self._delivery_owner.tasks():
            if (
                task.request.runtime_id == self._runtime_id
                and task.state is DeliveryTaskState.QUEUED
            ):
                self._delivery_owner.mark_stale(task.task_id, reason)
        self.pump_delivery()

    def _delivery_task_is_active(self) -> bool:
        task = self.current_delivery_task()
        return (
            task is not None
            and not task.state.is_terminal
            and task.state is not DeliveryTaskState.QUEUED
        )

    def _sync_delivery_state(self, state: ExportState) -> None:
        task_id = self._current_task_id
        if task_id is None:
            return
        task = self._delivery_owner.task(task_id)
        if task is None or task.state.is_terminal:
            return
        if state.job_id != task_id:
            return
        if state.status is ExportStatus.PREFLIGHT:
            self._delivery_owner.mark_preparing(task_id)
        elif state.status is ExportStatus.RUNNING:
            self._delivery_owner.mark_running(task_id)
        elif state.status is ExportStatus.CANCELLING:
            self._delivery_owner.mark_cancelling(task_id)
        if state.progress is not None:
            self._delivery_owner.report_progress(
                task_id,
                state.progress.fraction_completed,
                stage=state.status.value,
            )
        if state.status is ExportStatus.COMPLETED:
            self._settle_video_success(task)
        elif state.status in (ExportStatus.ERROR, ExportStatus.CANCELLED):
            self._settle_failure(task, state)

    def _settle_video_success(self, task: DeliveryTask) -> None:
        task_id = task.task_id
        if task_id in self._settled_task_ids:
            return
        if not _target_is_pending(task, DeliveryTargetKind.VIDEO):
            # The video already settled; later pumps must not re-advance the
            # task while the SRT is still publishing.
            return
        receipt = self._coordinator.receipt
        if receipt is None or receipt.job_id != task_id:
            self._record_failed_target(
                task,
                DeliveryTargetKind.VIDEO,
                code="export_output_validation_failed",
            )
        else:
            self._delivery_owner.record_target_result(
                task_id,
                DeliveryTargetResult(
                    DeliveryTargetKind.VIDEO,
                    task.request.video_target_path,
                    DeliveryTargetState.PUBLISHED,
                    size_bytes=receipt.output_size_bytes,
                    publication=receipt.publication,
                ),
            )
        current = self._delivery_owner.task(task_id)
        if current is not None:
            self._advance_delivery(current)

    def _settle_failure(self, task: DeliveryTask, state: ExportState) -> None:
        task_id = task.task_id
        if task_id in self._settled_task_ids:
            return
        if not _target_is_pending(task, DeliveryTargetKind.VIDEO):
            return
        error = state.error
        cancelled = state.status is ExportStatus.CANCELLED
        if cancelled:
            self._task_cancel_requested = True
        code = (
            "export_cancelled"
            if cancelled
            else (
                "export_backend_unexpected"
                if error is None
                else error.code
            )
        )
        self._delivery_owner.record_target_result(
            task_id,
            DeliveryTargetResult(
                DeliveryTargetKind.VIDEO,
                task.request.video_target_path,
                (
                    DeliveryTargetState.CANCELLED
                    if cancelled
                    else DeliveryTargetState.FAILED
                ),
                error_code=code,
                publication=None if error is None else error.publication,
            ),
        )
        current = self._delivery_owner.task(task_id)
        if current is not None:
            self._advance_delivery(current)

    def _advance_delivery(self, task: DeliveryTask) -> None:
        """Run the next independent target or close the task honestly."""

        if task is None or task.state.is_terminal:
            return
        pending = tuple(
            target
            for target in task.targets
            if target.state is DeliveryTargetState.PENDING
        )
        if not pending:
            self._finish_delivery_task(task)
            return
        sidecar_pending = any(
            target.kind is DeliveryTargetKind.CAPTION_SIDECAR
            for target in pending
        )
        if (
            sidecar_pending
            and not self._task_cancel_requested
            and not _target_is_pending(task, DeliveryTargetKind.VIDEO)
        ):
            self._submit_sidecar(task)
            return
        for target in pending:
            self._delivery_owner.record_target_result(
                task.task_id,
                replace(
                    target,
                    state=DeliveryTargetState.NOT_ATTEMPTED,
                    error_code=(
                        "delivery_cancelled_before_publish"
                        if self._task_cancel_requested
                        else "delivery_target_not_started"
                    ),
                ),
            )
        current = self._delivery_owner.task(task.task_id)
        if current is not None:
            self._finish_delivery_task(current)

    def _finish_delivery_task(self, task: DeliveryTask) -> None:
        task_id = task.task_id
        if task_id in self._settled_task_ids:
            return
        # A terminal task releases its prepared output plans; a retry or
        # redelivery is always a new task with its own preparation.
        self._prepared_sidecars.pop(task_id, None)
        failed = tuple(
            target
            for target in task.targets
            if target.state
            in (
                DeliveryTargetState.FAILED,
                DeliveryTargetState.CANCELLED,
                DeliveryTargetState.NOT_ATTEMPTED,
            )
        )
        code = None if not failed else failed[0].error_code
        message = (
            None
            if code is None
            else _stable_export_message(code, "publish")
        )
        self._delivery_owner.finish(
            task_id,
            cancelled=self._task_cancel_requested,
            error_code=code,
            error_message=message,
            error_phase=None if code is None else "publish",
        )
        self._settled_task_ids.add(task_id)
        # Keep polling until pump() releases the whole-task lease; stopping here
        # would strand the terminal observation and leave the global slot held.
        self._timer.start()

    def _prepare_delivery_outputs(self, task: DeliveryTask) -> None:
        """Resolve the exact output plans before the RUNNING stage starts.

        ``PREPARING`` is a real stage and not a decoration: the frozen caption
        facts are turned into the one immutable SRT plan the publisher consumes,
        and the coordinator (video paths) resolves its encoding plan, profile
        and provider capabilities, validates the exact target and opens the
        media/encoder resources before the first frame is rendered.
        """

        if not task.request.requests_sidecar:
            return
        plan = self._build_sidecar_plan(task)
        if plan is not None:
            self._prepared_sidecars[task.task_id] = plan

    def _build_sidecar_plan(
        self,
        task: DeliveryTask,
    ) -> CaptionSidecarPlan | None:
        """Build the one frozen SRT plan, or ``None`` when facts are unusable."""

        request = task.request
        if (
            request.sidecar_target_path is None
            or request.sidecar_target_observation is None
            or request.caption_track_id is None
            or request.caption_language is None
            or not request.caption_cues
        ):
            return None
        return CaptionSidecarPlan(
            job_id=task.task_id,
            project_id=request.project_id,
            timeline_id=request.timeline_id,
            project_revision=request.project_revision,
            track_id=request.caption_track_id,
            language=request.caption_language,
            edit_rate=request.summary.edit_rate,
            cues=request.caption_cues,
            target_path=request.sidecar_target_path,
            target_observation=request.sidecar_target_observation,
        )

    def _submit_sidecar(self, task: DeliveryTask) -> None:
        task_id = task.task_id
        if task_id in self._sidecar_submitted:
            return
        plan = self._prepared_sidecars.pop(task_id, None)
        if plan is None:
            plan = self._build_sidecar_plan(task)
        if plan is None:
            self._record_failed_target(
                task,
                DeliveryTargetKind.CAPTION_SIDECAR,
                code="export_caption_sidecar_unrepresentable",
            )
            current = self._delivery_owner.task(task_id)
            if current is not None:
                self._finish_delivery_task(current)
            return
        self._sidecar_submitted.add(task_id)
        self._delivery_owner.mark_running(task_id)
        self._delivery_owner.report_progress(task_id, None, stage="publish")
        self._timer.start()
        future = self._sidecar_executor.submit(_publish_caption_sidecar, plan)
        future.add_done_callback(
            lambda completed, task_id=task_id: self._emit_sidecar(
                task_id,
                completed,
            )
        )

    def _emit_sidecar(self, task_id: str, future) -> None:
        try:
            receipt = future.result()
            error = None
        except BaseException as failure:  # noqa: BLE001 - carried to the owner
            receipt = None
            error = failure
        try:
            self._signals.sidecar.emit(
                _SidecarOutcome(task_id, receipt, error)
            )
        except RuntimeError:
            # The Qt object was already torn down; a late publication result is
            # discarded instead of reviving a closed tab.
            return

    @Slot(object)
    def _receive_sidecar(self, outcome: object) -> None:
        if self._closed or not isinstance(outcome, _SidecarOutcome):
            return
        task = self._delivery_owner.task(outcome.task_id)
        if task is None or task.state.is_terminal:
            return
        if task.request.sidecar_target_path is None:
            return
        if outcome.receipt is not None:
            # A publication that reached the real target is recorded as
            # published even when a cancel was requested while it was running.
            self._delivery_owner.record_target_result(
                outcome.task_id,
                DeliveryTargetResult(
                    DeliveryTargetKind.CAPTION_SIDECAR,
                    task.request.sidecar_target_path,
                    DeliveryTargetState.PUBLISHED,
                    size_bytes=getattr(outcome.receipt, "size_bytes", None),
                    publication=getattr(
                        outcome.receipt,
                        "publication",
                        None,
                    ),
                ),
            )
        else:
            error = outcome.error
            code = (
                error.code.value
                if isinstance(error, ExportBackendError)
                else "export_caption_sidecar_unrepresentable"
            )
            self._delivery_owner.record_target_result(
                outcome.task_id,
                DeliveryTargetResult(
                    DeliveryTargetKind.CAPTION_SIDECAR,
                    task.request.sidecar_target_path,
                    DeliveryTargetState.FAILED,
                    error_code=code,
                    publication=getattr(error, "publication", None),
                ),
            )
        current = self._delivery_owner.task(outcome.task_id)
        if current is not None:
            self._finish_delivery_task(current)
        self.pump_delivery()
        self._notify_delivery_queue_changed()

    def pump_delivery(self) -> None:
        if self._closed:
            return
        rate = self._project.sequence.program_settings.edit_rate
        end_frame = _frame_index(self._project.timeline.duration, rate)
        self._panel._product_delivery_context(
            self._binding_token,
            edit_rate_text=f"{rate.numerator}/{rate.denominator}",
            program_end_frames=end_frame,
            has_main_captions=(
                self._project.sequence.main_caption_track_id is not None
            ),
        )
        from PySide6.QtCore import QCoreApplication

        task = self.current_delivery_task()
        detail = ""
        if task is not None:
            if task.progress is not None:
                detail = f"{float(task.progress) * 100.0:.1f}%"
            elif task.stage == "publish":
                detail = QCoreApplication.translate(
                    "ExportPanel",
                    "Publishing subtitles",
                )
            if task.error_code:
                detail = f"[{task.error_code}]"
        self._panel._product_delivery_task_status(
            self._binding_token,
            state=None if task is None else task.state,
            detail_text=detail,
            current_task_id=self._current_task_id,
        )
        self._panel._product_delivery_queue(
            self._binding_token,
            tasks=self._delivery_owner.tasks(),
            recent=self._delivery_owner.recent_summaries,
            scheduling_paused=self._delivery_owner.scheduling_paused,
        )

    def commit_export_launch(self, lease_id: EntityId, job_id: EntityId) -> None:
        self._ensure_open()
        if self._lease_id is not None or self._lease_job_id is not None:
            raise RuntimeError("Export runtime already owns a launch capability")
        state = self._coordinator.state
        task = self._delivery_owner.task(job_id)
        if task is None or task.state.is_terminal:
            raise RuntimeError(
                "Export launch task identity changed before lease binding"
            )
        if state.status in _ACTIVE_EXPORT_STATUSES and state.job_id != job_id:
            raise RuntimeError(
                "Export launch job identity changed before lease binding"
            )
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
        """Report the delivery task while any of its files is still executing.

        The video coordinator reaching its terminal is not the task terminal:
        an in-flight SRT publication keeps the task active, so Close and Exit
        must wait for or cancel the real publication.
        """

        task = self.current_delivery_task()
        if (
            task is None
            or task.state.is_terminal
            or task.state is DeliveryTaskState.QUEUED
        ):
            return None
        observation_id = self._task_observation_id
        if observation_id is None:
            raise RuntimeError(
                "Active delivery lacks its task observation identity"
            )
        cancelling = task.state is DeliveryTaskState.CANCELLING
        allowed = (
            (ExitTaskAction.WAIT,)
            if cancelling
            else (ExitTaskAction.WAIT, ExitTaskAction.CANCEL)
        )
        publishing = (
            task.state is DeliveryTaskState.RUNNING
            and any(
                target.kind is DeliveryTargetKind.CAPTION_SIDECAR
                and target.state is DeliveryTargetState.PENDING
                for target in task.targets
            )
        )
        return ExitTaskObservation(
            observation_id,
            ExitTaskKind.EXPORT,
            (
                ExitTaskPhase.CANCELLATION_REQUESTED
                if cancelling
                else ExitTaskPhase.RUNNING
            ),
            _translate("Delivery"),
            _translate(
                "Cancellation requested"
                if cancelling
                else (
                    "Publishing subtitles"
                    if publishing
                    else "Running"
                )
            ),
            allowed,
            tuple(
                (
                    action,
                    _translate(
                        "Wait for the delivery to reach a real terminal state"
                        if action is ExitTaskAction.WAIT
                        else "Request cooperative delivery cancellation and "
                        "wait for terminal"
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
            self.cancel_export()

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
        *,
        timeline_range: TimeRange | None = None,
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
                # Export owns no whole-file cadence requirement: a provisional
                # Asset is admitted from the quick index and proven on the
                # intervals this job actually consumes. Verified Assets keep
                # their persisted cadence facts without a second full scan here.
                provisional_cadence_mode=CadenceProbeMode.NONE,
                ready_cadence_mode=CadenceProbeMode.NONE,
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
                timeline_range=timeline_range,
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
        self._sync_delivery_state(state)
        observation = self.observe_export()
        self._project_panel(state)
        self.pump_delivery()
        terminal_lease = None
        terminal_job = None
        task_active = self._delivery_task_is_active()
        if (
            self._lease_id is not None
            and self._lease_job_id is not None
            and state.status not in _ACTIVE_EXPORT_STATUSES
            and not task_active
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
        if state.status in _ACTIVE_EXPORT_STATUSES or (
            self._delivery_task_is_active()
        ):
            self._timer.start()
        else:
            self._timer.stop()

    def close(self) -> None:
        if self._closed:
            return
        self._invalidate_batch(stale=False)
        # Record a terminal coordinator state that has not been pumped yet
        # before applying the whole-task close gate.
        self.pump()
        if self._delivery_task_is_active():
            raise RuntimeError(
                "Active delivery must reach terminal before runtime teardown"
            )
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
        self.mark_delivery_tasks_stale("origin_tab_closed")
        self._panel._product_release(self._binding_token)
        self._retire_backend_diagnostic_window()
        self._closed = True
        # Every publication already reached its real terminal, so teardown
        # never blocks the GUI thread or discards a delivery result.
        self._sidecar_executor.shutdown(wait=False, cancel_futures=True)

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
            job = _translate(
                "Frozen task: {width}×{height} @ {numerator}/{denominator}"
            ).format(
                width=video.width,
                height=video.height,
                numerator=video.frame_rate.numerator,
                denominator=video.frame_rate.denominator,
            )
        publication = None
        if isinstance(receipt, ExportReceipt):
            publication = receipt.publication
        elif state.error is not None:
            publication = state.error.publication
        self._panel._product_project_task(
            self._binding_token,
            state=_panel_export_state(state),
            current_canvas_row=0,
            job_canvas_text=(
                _translate("Current project: {canvas}").format(canvas=current)
                if request is None
                else job
            ),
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


def _frame_index(value: Time, rate: FrameRate) -> int:
    position = value.to_fraction() * Fraction(
        rate.numerator, rate.denominator
    )
    return -(-position.numerator // position.denominator)


_DELIVERY_COMMAND_CODE_ALIASES = {
    DeliveryIssueCode.TARGET_STALE.value: "export_target_stale",
    DeliveryIssueCode.TARGET_INVALID.value: "export_target_invalid",
    DeliveryIssueCode.TARGET_UNOBSERVED.value: "export_target_unobservable",
    DeliveryIssueCode.TARGET_CONFLICT.value: "export_target_invalid",
}


def _target_is_pending(
    task: DeliveryTask,
    kind: DeliveryTargetKind,
) -> bool:
    return any(
        target.kind is kind
        and target.state is DeliveryTargetState.PENDING
        for target in task.targets
    )


def _delivery_target_error(
    code: str,
    path: str | None,
    phase: str,
) -> CommandOwnerError:
    details: tuple[tuple[str, str], ...] = ()
    if path is not None:
        details = (("path", path),)
    return CommandOwnerError(
        "export",
        code,
        _stable_export_message(code, phase),
        phase=phase,
        details=details,
    )


def _delivery_command_error(
    error: DeliveryValidationError,
    phase: str,
) -> CommandOwnerError:
    details = error.details + (("delivery_reason", error.code.value),)
    if error.path is not None:
        details = details + (("path", error.path),)
    code = _DELIVERY_COMMAND_CODE_ALIASES.get(
        error.code.value,
        error.code.value,
    )
    return CommandOwnerError(
        "export",
        code,
        _stable_export_message(code, phase),
        phase=phase,
        details=details,
    )


def _stable_export_message(code: str, phase: str) -> str:
    """Readable, localized explanation for one typed Export failure code."""

    message = _stable_export_source_message(code, phase)
    return _translate(message)


def _stable_export_source_message(code: str, phase: str) -> str:
    """Stable English source for one failure code, before translation."""

    backend_message = _EXPORT_BACKEND_STABLE_MESSAGES.get(code)
    if backend_message is not None:
        return backend_message
    delivery_message = _DELIVERY_STABLE_MESSAGES.get(code)
    if delivery_message is not None:
        return delivery_message
    if code == "delivery_target_unobserved":
        return "Delivery blocked: choose a delivery target file first."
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
