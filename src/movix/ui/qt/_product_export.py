from __future__ import annotations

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
