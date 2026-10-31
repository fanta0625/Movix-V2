from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction
from threading import Event, RLock
from typing import Protocol
from uuid import uuid4

from movix.core import LocalFileObservation, Time
from movix.media import LutLibrary, default_lut_library
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramFullSemantics,
    ProgramRangeSemantics,
)

from .backend import (
    ExportBackendRequest,
    ExportReceipt,
    _validate_export_target,
    export_with_pyav,
)
from .errors import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportPhase,
    ExportPlanError,
    _UnexpectedBackendFailure,
)
from .models import ExportPlan, ExportPresetId
from .planning import build_export_plan
from .profiles import EncoderProfileFamily, ProviderVariant
from .report import ExportPublicationReport
from .resolving import ExecutionPolicy, resolve_encoding_spec


class ExportStatus(str, Enum):
    IDLE = "idle"
    PREFLIGHT = "preflight"
    RUNNING = "running"
    CANCELLING = "cancelling"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ERROR = "error"
    CLOSED = "closed"


class ExportCoordinatorErrorCode(str, Enum):
    JOB_ACTIVE = "export_job_active"
    COORDINATOR_CLOSED = "export_coordinator_closed"
    RETRY_UNAVAILABLE = "export_retry_unavailable"


@dataclass(frozen=True, slots=True)
class ExportProgress:
    completed_video_frames: int
    total_video_frames: int
    completed_audio_frames: int
    total_audio_frames: int
    rendered_through: Time

    def __post_init__(self) -> None:
        values = (
            ("completed_video_frames", self.completed_video_frames),
            ("total_video_frames", self.total_video_frames),
            ("completed_audio_frames", self.completed_audio_frames),
            ("total_audio_frames", self.total_audio_frames),
        )
        for field, value in values:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field} must be a non-negative integer")
        if self.completed_video_frames > self.total_video_frames:
            raise ValueError("completed video frames exceed the total")
        if self.completed_audio_frames > self.total_audio_frames:
            raise ValueError("completed audio frames exceed the total")
        if not isinstance(self.rendered_through, Time):
            raise TypeError("rendered_through must be a Time")

    @property
    def fraction_completed(self) -> Fraction:
        video = Fraction(
            self.completed_video_frames,
            max(1, self.total_video_frames),
        )
        if self.total_audio_frames == 0:
            return video
        audio = Fraction(self.completed_audio_frames, self.total_audio_frames)
        return (video + audio) / 2


@dataclass(frozen=True, slots=True)
class ExportError:
    code: str
    message: str
    phase: str
    path: str | None = None
    entity_id: str | None = None
    details: tuple[tuple[str, str], ...] = ()
    diagnostics: tuple[str, ...] = ()
    retryable: bool = False
    publication: ExportPublicationReport | None = None

    def __post_init__(self) -> None:
        if not self.code or not isinstance(self.code, str):
            raise ValueError("ExportError code must be a non-empty string")
        if not isinstance(self.message, str):
            raise TypeError("ExportError message must be a string")
        if not self.phase or not isinstance(self.phase, str):
            raise ValueError("ExportError phase must be a non-empty string")
        details = tuple(tuple(pair) for pair in self.details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in details
        ):
            raise TypeError("ExportError details must contain string pairs")
        diagnostics = tuple(self.diagnostics)
        if any(not isinstance(value, str) for value in diagnostics):
            raise TypeError("ExportError diagnostics must contain strings")
        object.__setattr__(self, "details", tuple(sorted(details)))
        object.__setattr__(self, "diagnostics", diagnostics)


@dataclass(frozen=True, slots=True)
class ExportState:
    job_id: str | None
    status: ExportStatus
    progress: ExportProgress | None
    target_path: str | None
    error: ExportError | None

    def __post_init__(self) -> None:
        if not isinstance(self.status, ExportStatus):
            raise TypeError("ExportState status must be an ExportStatus")
        if self.progress is not None and not isinstance(self.progress, ExportProgress):
            raise TypeError("ExportState progress must be ExportProgress or None")
        if self.error is not None and not isinstance(self.error, ExportError):
            raise TypeError("ExportState error must be ExportError or None")


@dataclass(frozen=True, slots=True)
class ExportCallbacks:
    cancelled: Callable[[], bool]
    phase_changed: Callable[[ExportPhase], None]
    progress: Callable[[int, int], None]


class ExportBackendPort(Protocol):
    def run(
        self,
        request: ExportBackendRequest,
        callbacks: ExportCallbacks,
    ) -> ExportReceipt: ...

    def cancel(self, job_id: str) -> None: ...

    def close(self) -> None: ...


class PyAVExportBackend:
    """Synchronous port adapter; all PyAV objects remain in the private backend."""

    def run(
        self,
        request: ExportBackendRequest,
        callbacks: ExportCallbacks,
    ) -> ExportReceipt:
        return export_with_pyav(
            request,
            cancelled=callbacks.cancelled,
            phase_changed=callbacks.phase_changed,
            progress=callbacks.progress,
        )

    def cancel(self, job_id: str) -> None:
        del job_id

    def close(self) -> None:
        return None


class ExportCoordinatorError(Exception):
    def __init__(self, code: ExportCoordinatorErrorCode, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class ExportCoordinator:
    """Own one platform-independent export job and one bounded worker."""

    def __init__(
        self,
        *,
        backend: ExportBackendPort,
        profile_family: EncoderProfileFamily,
        provider_variant: ProviderVariant,
        execution_policy: ExecutionPolicy = ExecutionPolicy(),
        job_id_factory: Callable[[], str] | None = None,
        lut_library: LutLibrary | None = None,
    ) -> None:
        if not isinstance(profile_family, EncoderProfileFamily):
            raise TypeError("profile_family must be an EncoderProfileFamily")
        if not isinstance(provider_variant, ProviderVariant):
            raise TypeError("provider_variant must be a ProviderVariant")
        if not isinstance(execution_policy, ExecutionPolicy):
            raise TypeError("execution_policy must be an ExecutionPolicy")
        for method in ("run", "cancel", "close"):
            if not callable(getattr(backend, method, None)):
                raise TypeError(f"backend must provide {method}()")
        self._backend: ExportBackendPort | None = backend
        self._profile_family = profile_family
        self._provider_variant = provider_variant
        self._execution_policy = execution_policy
        self._job_id_factory = job_id_factory or _new_job_id
        if lut_library is None:
            self._lut_library = default_lut_library()
        elif not isinstance(lut_library, LutLibrary):
            raise TypeError("lut_library must be a LutLibrary or None")
        else:
            self._lut_library = lut_library
        self._executor: ThreadPoolExecutor | None = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="movix-export",
        )
        self._lock = RLock()
        self._accepting = True
        self._closed = False
        self._active_job_id: str | None = None
        self._active_request: ExportBackendRequest | None = None
        self._last_request: ExportBackendRequest | None = None
        self._cancel_event: Event | None = None
        self._future: Future[None] | None = None
        self._receipt: ExportReceipt | None = None
        self._backend_diagnostics_observer: Callable[..., None] | None = None
        self._backend_phases: dict[str, ExportPhase] = {}
        self._state = ExportState(None, ExportStatus.IDLE, None, None, None)

    @property
    def state(self) -> ExportState:
        with self._lock:
            return self._state

    @property
    def receipt(self) -> ExportReceipt | None:
        with self._lock:
            return self._receipt

    @property
    def last_request(self) -> ExportBackendRequest | None:
        with self._lock:
            return self._last_request

    @property
    def retained_worker_count(self) -> int:
        with self._lock:
            return int(self._future is not None)

    @property
    def has_active_job(self) -> bool:
        with self._lock:
            return self._active_job_id is not None

    @property
    def is_closed(self) -> bool:
        with self._lock:
            return self._closed

    def _bind_backend_diagnostics_observer(
        self,
        observer: Callable[..., None] | None,
    ) -> None:
        if observer is not None and not callable(observer):
            raise TypeError("backend diagnostics observer must be callable or None")
        with self._lock:
            if self._closed:
                return
            self._backend_diagnostics_observer = observer

    def start(
        self,
        *,
        program: ProgramEvaluationSuccess,
        target_path: str,
        target_observation: LocalFileObservation,
        plan: ExportPlan | None = None,
        job_id: str | None = None,
    ) -> ExportState:
        """Submit only an exact admitted Program and frozen delivery target.

        A caller that already froze an exact plan (for example the Delivery
        owner, which freezes a preset, an explicit range and a caption policy)
        submits that immutable plan instead of rebuilding it here. A plan must
        always belong to the same Program project and timeline; the coordinator
        never accepts a plan for another frozen result.
        """
        if type(program) is not ProgramEvaluationSuccess:
            raise TypeError("program must be an exact ProgramEvaluationSuccess")
        if not isinstance(program.semantics, ProgramFullSemantics):
            if not isinstance(program.semantics, ProgramRangeSemantics):
                raise ValueError("Export requires FULL or RANGE Program semantics")
        if not isinstance(target_observation, LocalFileObservation):
            raise TypeError(
                "target_observation must be a LocalFileObservation"
            )
        if plan is not None:
            if not isinstance(plan, ExportPlan):
                raise TypeError("plan must be an ExportPlan or None")
            if (
                plan.project_id != program.correlation.project_id
                or plan.timeline_id != program.correlation.graph_id
            ):
                raise ValueError(
                    "Export plan must belong to the submitted Program"
                )
        with self._lock:
            self._ensure_accepting()
            self._ensure_no_active_job()
            if job_id is None:
                job_id = self._job_id_factory()
            elif not isinstance(job_id, str) or not job_id:
                raise ValueError("job_id must be a non-empty string or None")
            canvas = program.semantics.header.canvas_intent.canvas
            preset_id = (
                ExportPresetId.PORTRAIT_1080P_V0_1
                if canvas.height_pixels > canvas.width_pixels
                else ExportPresetId.LANDSCAPE_1080P_V0_1
            )
            try:
                if plan is None:
                    plan = build_export_plan(
                        program,
                        preset_id,
                        lut_library=self._lut_library,
                    )
                spec = resolve_encoding_spec(
                    plan,
                    self._profile_family,
                    self._provider_variant,
                )
                request = ExportBackendRequest(
                    job_id=job_id,
                    plan=plan,
                    spec=spec,
                    target_path=target_path,
                    target_observation=target_observation,
                    execution_policy=self._execution_policy,
                )
                _validate_export_target(
                    request.target_path,
                    observation=request.target_observation,
                    plan=request.plan,
                )
            except ExportPlanError as error:
                self._last_request = None
                self._receipt = None
                self._state = ExportState(
                    job_id,
                    ExportStatus.ERROR,
                    None,
                    target_path,
                    _from_plan_error(error),
                )
                return self._state
            except ExportBackendError as error:
                self._last_request = None
                self._receipt = None
                self._state = ExportState(
                    job_id,
                    ExportStatus.ERROR,
                    None,
                    target_path,
                    _from_backend_error(error),
                )
                return self._state
            return self._submit(request)

    def retry(
        self,
        target_observation: LocalFileObservation,
    ) -> ExportState:
        if not isinstance(target_observation, LocalFileObservation):
            raise TypeError(
                "target_observation must be a LocalFileObservation"
            )
        with self._lock:
            self._ensure_accepting()
            self._ensure_no_active_job()
            if (
                self._state.status not in (ExportStatus.ERROR, ExportStatus.CANCELLED)
                or self._last_request is None
            ):
                raise ExportCoordinatorError(
                    ExportCoordinatorErrorCode.RETRY_UNAVAILABLE,
                    "There is no failed or cancelled export job to retry",
                )
            try:
                _validate_export_target(
                    self._last_request.target_path,
                    observation=target_observation,
                    plan=self._last_request.plan,
                )
            except ExportBackendError as error:
                self._receipt = None
                self._state = ExportState(
                    self._state.job_id,
                    ExportStatus.ERROR,
                    self._state.progress,
                    self._last_request.target_path,
                    _from_backend_error(error),
                )
                return self._state
            request = replace(
                self._last_request,
                job_id=self._job_id_factory(),
                target_observation=target_observation,
            )
            return self._submit(request)

    def cancel(self) -> ExportState:
        with self._lock:
            if self._closed or self._active_job_id is None:
                return self._state
            job_id = self._active_job_id
            cancel_event = self._cancel_event
            backend = self._backend
            if cancel_event is not None:
                cancel_event.set()
            self._state = replace(self._state, status=ExportStatus.CANCELLING)
        if backend is not None:
            backend.cancel(job_id)
        return self.state

    def accept_phase(self, job_id: str, phase: ExportPhase) -> ExportState:
        with self._lock:
            if not self._is_current(job_id):
                return self._state
            self._backend_phases[job_id] = phase
            if self._state.status is ExportStatus.CANCELLING:
                return self._state
            status = (
                ExportStatus.PREFLIGHT
                if phase in (ExportPhase.RESOLVE, ExportPhase.PREFLIGHT)
                else ExportStatus.RUNNING
            )
            self._state = replace(self._state, status=status)
            return self._state

    def accept_progress(
        self,
        job_id: str,
        completed_video_frames: int,
        completed_audio_frames: int,
    ) -> ExportState:
        with self._lock:
            if not self._is_current(job_id) or self._active_request is None:
                return self._state
            plan = self._active_request.plan
            total_audio = plan.audio_frame_count if plan.has_audio_stream else 0
            current = self._state.progress
            if (
                isinstance(completed_video_frames, bool)
                or not isinstance(completed_video_frames, int)
                or completed_video_frames < 0
                or completed_video_frames > plan.video_frame_count
                or isinstance(completed_audio_frames, bool)
                or not isinstance(completed_audio_frames, int)
                or completed_audio_frames < 0
                or completed_audio_frames > total_audio
                or (
                    current is not None
                    and (
                        completed_video_frames < current.completed_video_frames
                        or completed_audio_frames < current.completed_audio_frames
                    )
                )
            ):
                return self._state
            progress = _progress_for_counts(
                plan,
                completed_video_frames,
                completed_audio_frames,
            )
            status = self._state.status
            if status is ExportStatus.PREFLIGHT:
                status = ExportStatus.RUNNING
            self._state = replace(self._state, status=status, progress=progress)
            return self._state

    def accept_completed(
        self,
        job_id: str,
        receipt: ExportReceipt,
    ) -> ExportState:
        with self._lock:
            if not self._is_current(job_id) or receipt.job_id != job_id:
                return self._state
            assert self._active_request is not None
            progress = _progress_for_counts(
                self._active_request.plan,
                self._active_request.plan.video_frame_count,
                (
                    self._active_request.plan.audio_frame_count
                    if self._active_request.plan.has_audio_stream
                    else 0
                ),
            )
            self._receipt = receipt
            self._state = ExportState(
                job_id,
                ExportStatus.COMPLETED,
                progress,
                receipt.target_path,
                None,
            )
            self._backend_phases.pop(job_id, None)
            self._release_active_job()
            return self._state

    def accept_error(
        self,
        job_id: str,
        error: ExportBackendError,
    ) -> ExportState:
        callback_request: ExportBackendRequest | None = None
        with self._lock:
            if not self._is_current(job_id):
                return self._state
            callback_request = self._active_request
            status = (
                ExportStatus.CANCELLED
                if error.code is ExportBackendErrorCode.CANCELLED
                else ExportStatus.ERROR
            )
            self._receipt = None
            self._state = replace(
                self._state,
                status=status,
                error=_from_backend_error(error),
            )
            if error.code is ExportBackendErrorCode.CANCELLED:
                self._backend_phases.pop(job_id, None)
            self._release_active_job()
            state = self._state
        if (
            callback_request is not None
            and error.code is not ExportBackendErrorCode.CANCELLED
        ):
            self._emit_backend_diagnostics(
                request=callback_request,
                error=error,
                phase=error.phase,
                late_discarded=False,
            )
        return state

    def wait_for_terminal(self, timeout: float | None = None) -> ExportState:
        with self._lock:
            future = self._future
        if future is not None:
            future.result(timeout=timeout)
        return self.state

    def close(self) -> ExportState:
        with self._lock:
            if self._closed:
                return self._state
            self._accepting = False
            job_id = self._active_job_id
            cancel_event = self._cancel_event
            future = self._future
            backend = self._backend
            executor = self._executor
            if cancel_event is not None:
                cancel_event.set()
            if job_id is not None:
                self._state = replace(self._state, status=ExportStatus.CANCELLING)
        if backend is not None and job_id is not None:
            backend.cancel(job_id)
        if future is not None:
            try:
                future.result()
            except Exception:
                pass
        try:
            if backend is not None:
                backend.close()
        finally:
            if executor is not None:
                executor.shutdown(wait=True, cancel_futures=True)
        with self._lock:
            self._closed = True
            self._active_job_id = None
            self._active_request = None
            self._last_request = None
            self._cancel_event = None
            self._future = None
            self._receipt = None
            self._backend = None
            self._executor = None
            self._backend_diagnostics_observer = None
            self._backend_phases.clear()
            self._state = ExportState(None, ExportStatus.CLOSED, None, None, None)
            return self._state

    def _submit(self, request: ExportBackendRequest) -> ExportState:
        assert self._executor is not None
        self._active_job_id = request.job_id
        self._active_request = request
        self._last_request = request
        self._cancel_event = Event()
        self._backend_phases.clear()
        self._backend_phases[request.job_id] = ExportPhase.RENDER
        self._receipt = None
        self._state = ExportState(
            request.job_id,
            ExportStatus.PREFLIGHT,
            _progress_for_counts(request.plan, 0, 0),
            request.target_path,
            None,
        )
        future = self._executor.submit(self._run_job, request, self._cancel_event)
        self._future = future
        future.add_done_callback(
            lambda completed, job_id=request.job_id: self._release_future(
                job_id,
                completed,
            )
        )
        return self._state

    def _run_job(self, request: ExportBackendRequest, cancel_event: Event) -> None:
        backend = self._backend
        if backend is None:
            return
        callbacks = ExportCallbacks(
            cancelled=cancel_event.is_set,
            phase_changed=lambda phase: self.accept_phase(request.job_id, phase),
            progress=lambda video, audio: self.accept_progress(
                request.job_id,
                video,
                audio,
            ),
        )
        try:
            receipt = backend.run(request, callbacks)
        except ExportBackendError as error:
            self.accept_error(request.job_id, error)
        except Exception as error:
            self._accept_unexpected_backend_exception(request, cancel_event, error)
        else:
            self.accept_completed(request.job_id, receipt)

    def _accept_unexpected_backend_exception(
        self,
        request: ExportBackendRequest,
        cancel_event: Event,
        exception: Exception,
    ) -> None:
        failure = (
            exception
            if isinstance(exception, _UnexpectedBackendFailure)
            else None
        )
        publication = None if failure is None else failure.publication
        original = exception if failure is None else failure.original
        with self._lock:
            current = self._is_current(request.job_id)
            phase = self._backend_phases.get(request.job_id)
            if phase is None:
                if not current:
                    return
                phase = ExportPhase.RENDER
            if current:
                error = ExportBackendError(
                    code=ExportBackendErrorCode.BACKEND_UNEXPECTED,
                    message="The export backend failed unexpectedly",
                    phase=phase,
                    publication=publication,
                )
                self._receipt = None
                self._state = replace(
                    self._state,
                    status=ExportStatus.ERROR,
                    error=_from_backend_error(error),
                )
                self._release_active_job()
            self._backend_phases.pop(request.job_id, None)
            cancelled = cancel_event.is_set()
        if current:
            if not cancelled:
                self._emit_backend_diagnostics(
                    request=request,
                    exception=original,
                    phase=phase,
                    late_discarded=False,
                )
            return
        self._emit_backend_diagnostics(
            request=request,
            exception=original,
            phase=phase,
            late_discarded=True,
        )

    def _emit_backend_diagnostics(
        self,
        *,
        request: ExportBackendRequest,
        error: ExportBackendError | None = None,
        exception: BaseException | None = None,
        phase: ExportPhase,
        late_discarded: bool,
    ) -> None:
        with self._lock:
            observer = self._backend_diagnostics_observer
        if not callable(observer):
            return
        try:
            observer(
                request=request,
                job_id=request.job_id,
                error=error,
                exception=exception,
                phase=phase,
                late_discarded=late_discarded,
            )
        except Exception:
            return

    def _release_future(self, job_id: str, future: Future[None]) -> None:
        del job_id
        with self._lock:
            if self._future is future:
                self._future = None

    def _release_active_job(self) -> None:
        self._active_job_id = None
        self._active_request = None
        self._cancel_event = None

    def _is_current(self, job_id: str) -> bool:
        return not self._closed and self._active_job_id == job_id

    def _ensure_accepting(self) -> None:
        if not self._accepting or self._closed:
            raise ExportCoordinatorError(
                ExportCoordinatorErrorCode.COORDINATOR_CLOSED,
                "Export coordinator is closed",
            )

    def _ensure_no_active_job(self) -> None:
        if self._active_job_id is not None:
            raise ExportCoordinatorError(
                ExportCoordinatorErrorCode.JOB_ACTIVE,
                "This export coordinator already has an active job",
            )


def _new_job_id() -> str:
    return f"export-{uuid4().hex}"


def _progress_for_counts(
    plan: ExportPlan,
    completed_video_frames: int,
    completed_audio_frames: int,
) -> ExportProgress:
    video_time = Time(
        completed_video_frames * plan.preset.video.frame_rate.denominator,
        plan.preset.video.frame_rate.numerator,
    )
    total_audio = plan.audio_frame_count if plan.has_audio_stream else 0
    if total_audio:
        audio_time = Time(completed_audio_frames, plan.preset.audio.sample_rate)
        rendered_through = min(video_time, audio_time)
    else:
        rendered_through = video_time
    rendered_through = min(rendered_through, plan.encoded_duration)
    return ExportProgress(
        completed_video_frames=completed_video_frames,
        total_video_frames=plan.video_frame_count,
        completed_audio_frames=completed_audio_frames,
        total_audio_frames=total_audio,
        rendered_through=rendered_through,
    )


def _from_plan_error(error: ExportPlanError) -> ExportError:
    return ExportError(
        code=error.code.value,
        message=error.message,
        phase="plan",
        path=error.path,
        entity_id=error.entity_id,
        details=error.details,
        retryable=False,
    )


def _from_backend_error(error: ExportBackendError) -> ExportError:
    publication = error.publication
    if publication is None and error.path is not None:
        publication = ExportPublicationReport(
            target_path=error.path,
            target_preserved=True,
            temporary_cleaned=True,
        )
    return ExportError(
        code=error.code.value,
        message=error.message,
        phase=error.phase.value,
        path=error.path,
        entity_id=error.entity_id,
        details=error.details,
        diagnostics=error.diagnostics,
        retryable=error.code in _RETRYABLE_BACKEND_ERRORS,
        publication=publication,
    )


_RETRYABLE_BACKEND_ERRORS = frozenset(
    {
        ExportBackendErrorCode.MEDIA_OFFLINE,
        ExportBackendErrorCode.MEDIA_CHANGED,
        ExportBackendErrorCode.MEDIA_REVISION_UNVERIFIABLE,
        ExportBackendErrorCode.DECODER_FAILED,
        ExportBackendErrorCode.RESAMPLE_FAILED,
        ExportBackendErrorCode.ENCODER_UNAVAILABLE,
        ExportBackendErrorCode.MUXER_UNAVAILABLE,
        ExportBackendErrorCode.FILTER_UNAVAILABLE,
        ExportBackendErrorCode.ENCODER_OPEN_FAILED,
        ExportBackendErrorCode.ENCODE_FAILED,
        ExportBackendErrorCode.MUXER_WRITE_FAILED,
        ExportBackendErrorCode.OUTPUT_VALIDATION_FAILED,
        ExportBackendErrorCode.DISK_FULL,
        ExportBackendErrorCode.PERMISSION_DENIED,
        ExportBackendErrorCode.CANCELLED,
    }
)


__all__ = [
    "ExportBackendPort",
    "ExportCallbacks",
    "ExportCoordinator",
    "ExportCoordinatorError",
    "ExportCoordinatorErrorCode",
    "ExportError",
    "ExportProgress",
    "ExportState",
    "ExportStatus",
    "PyAVExportBackend",
]
