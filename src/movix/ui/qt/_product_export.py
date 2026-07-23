from __future__ import annotations

from dataclasses import dataclass
from os.path import normpath
from pathlib import Path
from types import MappingProxyType

from movix.app import CommandOwnerError, ExportCommandObservation
from movix.app._canvas_session import (
    _CanvasPreset,
    _CanvasSessionSnapshot,
    _CanvasSessionState,
)
from movix.export import (
    ExportBackendRequest,
    ExportCoordinator,
    ExportCoordinatorError,
    ExportError,
    ExportPresetId,
    ExportReceipt,
    ExportState,
    ExportStatus,
)


_CANVAS_EXPORT_PRESETS = MappingProxyType(
    {
        _CanvasPreset.LANDSCAPE: ExportPresetId.LANDSCAPE_1080P_V0_1,
        _CanvasPreset.PORTRAIT: ExportPresetId.PORTRAIT_1080P_V0_1,
    }
)
_OBSERVATION_READ_LIMIT = 8


@dataclass(frozen=True, slots=True)
class _ProductExportObservation:
    """One validated, non-cached product projection of the export owner."""

    session_id: str
    project_id: str
    timeline_id: str
    state: ExportState
    request: ExportBackendRequest | None
    receipt: ExportReceipt | None
    canvas: _CanvasSessionSnapshot
    job_canvas: _CanvasPreset | None


class _CommandExportAdapter:
    """Private product leaf from one Canvas session to one export owner."""

    __slots__ = (
        "_session_id",
        "_project_id",
        "_timeline_id",
        "_coordinator",
        "_canvas_state",
    )

    def __init__(
        self,
        *,
        session_id: str,
        project_id: str,
        timeline_id: str,
        coordinator: ExportCoordinator,
        canvas_state: _CanvasSessionState,
    ) -> None:
        _validate_identity(session_id, "session_id")
        _validate_identity(project_id, "project_id")
        _validate_identity(timeline_id, "timeline_id")
        if not isinstance(coordinator, ExportCoordinator):
            raise TypeError("coordinator must be an ExportCoordinator")
        if not isinstance(canvas_state, _CanvasSessionState):
            raise TypeError("canvas_state must be a _CanvasSessionState")
        self._session_id = session_id
        self._project_id = project_id
        self._timeline_id = timeline_id
        self._coordinator = coordinator
        self._canvas_state = canvas_state

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def project_id(self) -> str:
        return self._project_id

    @property
    def timeline_id(self) -> str:
        return self._timeline_id

    def observe(self) -> ExportCommandObservation:
        state, last_request, receipt = self._read_coherent_state()
        status = state.status
        if status in {ExportStatus.IDLE, ExportStatus.CLOSED}:
            return _empty_observation()
        if status in {ExportStatus.PREFLIGHT, ExportStatus.RUNNING}:
            return ExportCommandObservation(
                active_job_id=_require_job_id(state),
                cancel_available=True,
                retry_job_id=None,
                output_path=None,
            )
        if status is ExportStatus.CANCELLING:
            return ExportCommandObservation(
                active_job_id=_require_job_id(state),
                cancel_available=False,
                retry_job_id=None,
                output_path=None,
            )
        if status in {ExportStatus.ERROR, ExportStatus.CANCELLED}:
            job_id = _require_job_id(state)
            _require_target_path(state)
            if last_request is None:
                return _empty_observation()
            _validate_retry_request(
                state,
                last_request,
                project_id=self._project_id,
                timeline_id=self._timeline_id,
            )
            return ExportCommandObservation(
                active_job_id=None,
                cancel_available=False,
                retry_job_id=job_id,
                output_path=None,
            )
        if status is ExportStatus.COMPLETED:
            output_path = _validate_completed_output(state, receipt)
            return ExportCommandObservation(
                active_job_id=None,
                cancel_available=False,
                retry_job_id=None,
                output_path=output_path,
            )
        raise ValueError("ExportState contains an unsupported status")

    def start(
        self,
        *,
        target: Path,
        replace_existing: bool,
    ) -> CommandOwnerError | None:
        if not isinstance(target, Path):
            raise TypeError("target must be a Path")
        if not isinstance(replace_existing, bool):
            raise TypeError("replace_existing must be bool")
        snapshot = self._canvas_state.observe(session_id=self._session_id)
        if snapshot is None:
            raise ValueError("Canvas snapshot is missing or stale")
        if type(snapshot) is not _CanvasSessionSnapshot:
            raise TypeError("Canvas observe() must return a _CanvasSessionSnapshot")
        if snapshot.session_id != self._session_id:
            raise ValueError("Canvas snapshot session_id is stale")
        if snapshot.selected_preset is None:
            return CommandOwnerError(
                owner="export",
                code="canvas_unselected",
                message="Select a Canvas preset before exporting",
                phase="start",
                details=(),
            )
        preset_id = _map_canvas_preset(snapshot.selected_preset)
        try:
            state = self._coordinator.start(
                preset_id=preset_id,
                target_path=str(target),
                replace_existing=replace_existing,
            )
        except ExportCoordinatorError as error:
            return _from_coordinator_error(error, phase="start")
        state = _require_export_state(state)
        if state.status is ExportStatus.ERROR:
            error = state.error
            if not isinstance(error, ExportError):
                raise TypeError("ERROR ExportState must contain ExportError")
            return CommandOwnerError(
                owner="export",
                code=error.code,
                message=error.message,
                phase=error.phase,
                details=error.details,
            )
        return None

    def cancel(self) -> CommandOwnerError | None:
        try:
            state = self._coordinator.cancel()
        except ExportCoordinatorError as error:
            return _from_coordinator_error(error, phase="cancel")
        _require_export_state(state)
        return None

    def retry(self) -> CommandOwnerError | None:
        try:
            state = self._coordinator.retry()
        except ExportCoordinatorError as error:
            return _from_coordinator_error(error, phase="retry")
        _require_export_state(state)
        return None

    def _observe_product(
        self,
        *,
        session_id: str,
        project_id: str,
        timeline_id: str,
        canvas_state: _CanvasSessionState,
    ) -> _ProductExportObservation:
        """Read one strict product observation through this exact adapter."""

        _validate_identity(session_id, "session_id")
        _validate_identity(project_id, "project_id")
        _validate_identity(timeline_id, "timeline_id")
        if not isinstance(canvas_state, _CanvasSessionState):
            raise TypeError("canvas_state must be a _CanvasSessionState")
        if session_id != self._session_id:
            raise ValueError("product session_id does not match command adapter")
        if project_id != self._project_id:
            raise ValueError("product project_id does not match command adapter")
        if timeline_id != self._timeline_id:
            raise ValueError("product timeline_id does not match command adapter")
        if canvas_state is not self._canvas_state:
            raise ValueError("product canvas_state does not match command adapter")

        canvas = _require_canvas_snapshot(
            canvas_state.observe(session_id=session_id),
            session_id=session_id,
        )
        state, request, receipt = self._read_coherent_state()
        request, receipt, job_canvas = _validate_product_export_truth(
            state,
            request,
            receipt,
            project_id=project_id,
            timeline_id=timeline_id,
        )
        return _ProductExportObservation(
            session_id=session_id,
            project_id=project_id,
            timeline_id=timeline_id,
            state=state,
            request=request,
            receipt=receipt,
            canvas=canvas,
            job_canvas=job_canvas,
        )

    def _read_coherent_state(
        self,
    ) -> tuple[ExportState, ExportBackendRequest | None, ExportReceipt | None]:
        for _ in range(_OBSERVATION_READ_LIMIT):
            state_before = _require_export_state(self._coordinator.state)
            last_request = self._coordinator.last_request
            receipt = self._coordinator.receipt
            state_after = _require_export_state(self._coordinator.state)
            if _observation_state_key(state_before) == _observation_state_key(
                state_after
            ):
                _validate_optional_request(last_request)
                _validate_optional_receipt(receipt)
                return state_after, last_request, receipt
        raise RuntimeError("ExportCoordinator state did not stabilize while observing")


def _map_canvas_preset(value: _CanvasPreset) -> ExportPresetId:
    if type(value) is not _CanvasPreset:
        raise TypeError("Canvas preset must be a _CanvasPreset")
    try:
        return _CANVAS_EXPORT_PRESETS[value]
    except KeyError as error:
        raise ValueError("Canvas preset has no export mapping") from error


def _require_canvas_snapshot(
    value: object,
    *,
    session_id: str,
) -> _CanvasSessionSnapshot:
    if value is None:
        raise ValueError("Canvas snapshot is missing or stale")
    if type(value) is not _CanvasSessionSnapshot:
        raise TypeError("Canvas observe() must return a _CanvasSessionSnapshot")
    if value.session_id != session_id:
        raise ValueError("Canvas snapshot session_id is stale")
    if value.selected_preset is not None and type(value.selected_preset) is not _CanvasPreset:
        raise TypeError("Canvas snapshot preset must be a _CanvasPreset or None")
    return value


def _validate_product_export_truth(
    state: ExportState,
    request: ExportBackendRequest | None,
    receipt: ExportReceipt | None,
    *,
    project_id: str,
    timeline_id: str,
) -> tuple[ExportBackendRequest | None, ExportReceipt | None, _CanvasPreset | None]:
    status = state.status
    if status in {ExportStatus.IDLE, ExportStatus.CLOSED}:
        if state.job_id is not None or state.target_path is not None:
            raise ValueError("idle/closed ExportState must not retain job or target")
        if request is not None or receipt is not None:
            raise ValueError("idle/closed export observation must not retain job truth")
        return None, None, None

    _require_job_id(state)
    _require_target_path(state)
    if status in {
        ExportStatus.PREFLIGHT,
        ExportStatus.RUNNING,
        ExportStatus.CANCELLING,
    }:
        if request is None:
            raise TypeError("active ExportState requires an ExportBackendRequest")
        _validate_product_request(
            state,
            request,
            project_id=project_id,
            timeline_id=timeline_id,
        )
        if receipt is not None:
            raise ValueError("active export observation must not contain a receipt")
        return request, None, _reverse_canvas_preset(request.plan.preset.id)

    if status in {ExportStatus.ERROR, ExportStatus.CANCELLED}:
        if receipt is not None:
            raise ValueError("retry export observation must not contain a receipt")
        if request is None:
            if status is ExportStatus.CANCELLED:
                raise TypeError("CANCELLED ExportState requires a retry request")
            return None, None, None
        _validate_product_request(
            state,
            request,
            project_id=project_id,
            timeline_id=timeline_id,
        )
        return request, None, _reverse_canvas_preset(request.plan.preset.id)

    if status is ExportStatus.COMPLETED:
        if request is None:
            raise TypeError("COMPLETED ExportState requires an ExportBackendRequest")
        _validate_product_request(
            state,
            request,
            project_id=project_id,
            timeline_id=timeline_id,
        )
        if not isinstance(receipt, ExportReceipt):
            raise TypeError("COMPLETED ExportState requires an ExportReceipt")
        if receipt.job_id != request.job_id or receipt.job_id != state.job_id:
            raise ValueError("completed receipt job_id does not match request/state")
        if receipt.target_path != request.target_path or receipt.target_path != state.target_path:
            raise ValueError("completed receipt target does not match request/state")
        if isinstance(receipt.output_size_bytes, bool) or not isinstance(
            receipt.output_size_bytes, int
        ):
            raise TypeError("receipt output_size_bytes must be an integer")
        if receipt.output_size_bytes < 0:
            raise ValueError("receipt output_size_bytes must be non-negative")
        return request, receipt, _reverse_canvas_preset(request.plan.preset.id)

    raise ValueError("ExportState contains an unsupported status")


def _validate_product_request(
    state: ExportState,
    request: ExportBackendRequest,
    *,
    project_id: str,
    timeline_id: str,
) -> None:
    if request.job_id != state.job_id:
        raise ValueError("export request job_id does not match ExportState")
    if request.target_path != state.target_path:
        raise ValueError("export request target does not match ExportState")
    if request.plan.project_id != project_id:
        raise ValueError("export request project_id does not match adapter")
    if request.plan.timeline_id != timeline_id:
        raise ValueError("export request timeline_id does not match adapter")


def _reverse_canvas_preset(value: object) -> _CanvasPreset:
    if not isinstance(value, ExportPresetId):
        raise TypeError("request plan preset id must be an ExportPresetId")
    matches = tuple(
        canvas
        for canvas, export_preset in _CANVAS_EXPORT_PRESETS.items()
        if export_preset is value
    )
    if len(matches) != 1:
        raise ValueError("request preset must match exactly one Canvas preset")
    match = matches[0]
    if type(match) is not _CanvasPreset:
        raise TypeError("Canvas export mapping keys must be _CanvasPreset values")
    return match


def _empty_observation() -> ExportCommandObservation:
    return ExportCommandObservation(
        active_job_id=None,
        cancel_available=False,
        retry_job_id=None,
        output_path=None,
    )


def _require_export_state(value: object) -> ExportState:
    if not isinstance(value, ExportState):
        raise TypeError("ExportCoordinator state must be an ExportState")
    return value


def _observation_state_key(
    state: ExportState,
) -> tuple[ExportStatus, str | None, str | None, ExportError | None]:
    """Return only state fields that can change adapter observation semantics."""

    return state.status, state.job_id, state.target_path, state.error


def _require_job_id(state: ExportState) -> str:
    _validate_identity(state.job_id, "ExportState.job_id")
    return state.job_id


def _require_target_path(state: ExportState) -> str:
    _validate_identity(state.target_path, "ExportState.target_path")
    return state.target_path


def _validate_optional_request(value: object) -> None:
    if value is not None and not isinstance(value, ExportBackendRequest):
        raise TypeError(
            "ExportCoordinator last_request must be an ExportBackendRequest or None"
        )


def _validate_optional_receipt(value: object) -> None:
    if value is not None and not isinstance(value, ExportReceipt):
        raise TypeError("ExportCoordinator receipt must be an ExportReceipt or None")


def _validate_retry_request(
    state: ExportState,
    request: ExportBackendRequest,
    *,
    project_id: str,
    timeline_id: str,
) -> None:
    if request.job_id != state.job_id:
        raise ValueError("retry request job_id does not match ExportState")
    if request.target_path != state.target_path:
        raise ValueError("retry request target does not match ExportState")
    if request.plan.project_id != project_id:
        raise ValueError("retry request project_id does not match adapter")
    if request.plan.timeline_id != timeline_id:
        raise ValueError("retry request timeline_id does not match adapter")


def _validate_completed_output(
    state: ExportState,
    receipt: ExportReceipt | None,
) -> str:
    job_id = _require_job_id(state)
    target_path = _require_target_path(state)
    if not isinstance(receipt, ExportReceipt):
        raise TypeError("COMPLETED ExportState requires an ExportReceipt")
    if receipt.job_id != job_id:
        raise ValueError("receipt job_id does not match ExportState")
    if receipt.target_path != target_path:
        raise ValueError("receipt target does not match ExportState")
    return _validate_canonical_absolute_path(target_path)


def _validate_canonical_absolute_path(value: str) -> str:
    _validate_identity(value, "completed output path")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("completed output path must be absolute")
    if normpath(value) != value or str(path) != value:
        raise ValueError("completed output path must be canonical")
    return value


def _from_coordinator_error(
    error: ExportCoordinatorError,
    *,
    phase: str,
) -> CommandOwnerError:
    return CommandOwnerError(
        owner="export",
        code=error.code.value,
        message=error.message,
        phase=phase,
        details=(),
    )


def _validate_identity(value: object, field: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    if not value.strip():
        raise ValueError(f"{field} must be non-empty")
