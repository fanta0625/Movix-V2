from __future__ import annotations

from dataclasses import replace
from enum import Enum
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest

import movix.ui.qt as qt
import movix.ui.qt._product_export as product_export
from movix.app._canvas_session import (
    _CanvasPreset,
    _CanvasSessionSnapshot,
    _CanvasSessionState,
)
from movix.app.document_session import (
    CloseProjectRequest,
    DocumentSessionError,
    DocumentSessionErrorCode,
)
from movix.app.playback import PlaybackStatus
from movix.core import FrameRate, Project
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportCoordinator,
    ExportCoordinatorError,
    ExportCoordinatorErrorCode,
    ExportPhase,
    ExportPresetId,
    ExportState,
    ExportStatus,
    FakeExportBackend,
    LIBX264_REFERENCE_V1,
    SourceRevisionContext,
    STANDARD_H264_SDR_V1,
)
from movix.ui.qt._product_export import (
    _CANVAS_EXPORT_PRESETS,
    _CommandExportAdapter,
    _map_canvas_preset,
)

from tests.app.test_command_context import _preview_for, _provider, _ready_session
from tests.export.support import make_export_scenario


class _GatedBackend(FakeExportBackend):
    def __init__(self) -> None:
        super().__init__(auto_complete=False)
        self.entered = Event()
        self.release = Event()

    def run(self, request, callbacks):  # type: ignore[no-untyped-def]
        self.entered.set()
        if not self.release.wait(2.0):
            raise TimeoutError("gated export backend was not released")
        return super().run(request, callbacks)


def _coordinator(
    *,
    backend: FakeExportBackend | None = None,
    project: Project | None = None,
    timeline_id: str | None = None,
) -> tuple[ExportCoordinator, FakeExportBackend, Project, str]:
    if project is None:
        scenario = make_export_scenario()
        project = scenario.project
        timeline_id = scenario.timeline_id
    assert timeline_id is not None
    actual_backend = FakeExportBackend(auto_complete=False) if backend is None else backend
    job_ids = iter(f"adapter-job-{index}" for index in range(1, 20))
    coordinator = ExportCoordinator(
        project=project,
        timeline_id=timeline_id,
        backend=actual_backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(project_directory=None),
        job_id_factory=job_ids.__next__,
    )
    return coordinator, actual_backend, project, timeline_id


def _adapter(
    coordinator: ExportCoordinator,
    project: Project,
    timeline_id: str,
    *,
    session_id: str = "adapter-session",
    canvas: _CanvasSessionState | None = None,
    selected: _CanvasPreset | None = _CanvasPreset.LANDSCAPE,
) -> tuple[_CommandExportAdapter, _CanvasSessionState]:
    actual_canvas = _CanvasSessionState() if canvas is None else canvas
    actual_canvas.activate_ready_session(session_id=session_id)
    if selected is not None:
        actual_canvas.select(session_id=session_id, preset=selected)
    return (
        _CommandExportAdapter(
            session_id=session_id,
            project_id=project.id,
            timeline_id=timeline_id,
            coordinator=coordinator,
            canvas_state=actual_canvas,
        ),
        actual_canvas,
    )


def _wait_status(
    coordinator: ExportCoordinator,
    status: ExportStatus,
    *,
    timeout: float = 2.0,
) -> ExportState:
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        state = coordinator.state
        if state.status is status:
            return state
        sleep(0.005)
    raise AssertionError(
        f"export did not reach {status.value}; current={coordinator.state.status.value}"
    )


def _backend_failure(message: str = "injected export failure") -> ExportBackendError:
    return ExportBackendError(
        ExportBackendErrorCode.ENCODE_FAILED,
        message,
        ExportPhase.RENDER,
        path="owner-truth-only.mp4",
        details=(("reason", "injected"),),
        diagnostics=("backend diagnostic",),
    )


def test_adapter_constructor_validates_exact_identity_and_dependencies() -> None:
    coordinator, _, project, timeline_id = _coordinator()
    canvas = _CanvasSessionState()
    try:
        adapter = _CommandExportAdapter(
            session_id="session",
            project_id=project.id,
            timeline_id=timeline_id,
            coordinator=coordinator,
            canvas_state=canvas,
        )
        assert adapter.session_id == "session"
        assert adapter.project_id == project.id
        assert adapter.timeline_id == timeline_id

        for field in ("session_id", "project_id", "timeline_id"):
            arguments = {
                "session_id": "session",
                "project_id": project.id,
                "timeline_id": timeline_id,
                "coordinator": coordinator,
                "canvas_state": canvas,
            }
            arguments[field] = ""
            with pytest.raises(ValueError, match=field):
                _CommandExportAdapter(**arguments)  # type: ignore[arg-type]
            arguments[field] = object()
            with pytest.raises(TypeError, match=field):
                _CommandExportAdapter(**arguments)  # type: ignore[arg-type]
        with pytest.raises(TypeError, match="ExportCoordinator"):
            _CommandExportAdapter(
                session_id="session",
                project_id=project.id,
                timeline_id=timeline_id,
                coordinator=object(),  # type: ignore[arg-type]
                canvas_state=canvas,
            )
        with pytest.raises(TypeError, match="CanvasSessionState"):
            _CommandExportAdapter(
                session_id="session",
                project_id=project.id,
                timeline_id=timeline_id,
                coordinator=coordinator,
                canvas_state=object(),  # type: ignore[arg-type]
            )
    finally:
        coordinator.close()


def test_canvas_mapping_is_complete_exact_and_has_no_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert set(_CANVAS_EXPORT_PRESETS) == set(_CanvasPreset)
    assert len(_CANVAS_EXPORT_PRESETS) == 2
    assert (
        _map_canvas_preset(_CanvasPreset.LANDSCAPE)
        is ExportPresetId.LANDSCAPE_1080P_V0_1
    )
    assert (
        _map_canvas_preset(_CanvasPreset.PORTRAIT)
        is ExportPresetId.PORTRAIT_1080P_V0_1
    )

    class _UnknownPreset(str, Enum):
        SQUARE = "square"

    with pytest.raises(TypeError, match="Canvas preset"):
        _map_canvas_preset(_UnknownPreset.SQUARE)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="Canvas preset"):
        _map_canvas_preset("landscape")  # type: ignore[arg-type]
    monkeypatch.setattr(
        product_export,
        "_CANVAS_EXPORT_PRESETS",
        {_CanvasPreset.PORTRAIT: ExportPresetId.PORTRAIT_1080P_V0_1},
    )
    with pytest.raises(ValueError, match="no export mapping"):
        _map_canvas_preset(_CanvasPreset.LANDSCAPE)


def test_observation_matrix_for_idle_active_cancelling_cancelled_and_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = _GatedBackend()
    coordinator, _, project, timeline_id = _coordinator(backend=backend)
    adapter, _ = _adapter(coordinator, project, timeline_id)
    try:
        idle = adapter.observe()
        assert (idle.active_job_id, idle.cancel_available, idle.retry_job_id, idle.output_path) == (
            None,
            False,
            None,
            None,
        )

        target = tmp_path / "matrix.mp4"
        assert adapter.start(target=target, replace_existing=False) is None
        assert backend.entered.wait(2.0)
        preflight = adapter.observe()
        assert preflight.active_job_id == coordinator.state.job_id
        assert preflight.cancel_available is True
        assert preflight.retry_job_id is preflight.output_path is None

        backend.release.set()
        job_id = backend.wait_until_running()
        _wait_status(coordinator, ExportStatus.RUNNING)
        running = adapter.observe()
        assert running.active_job_id == job_id
        assert running.cancel_available is True
        assert running.retry_job_id is running.output_path is None

        monkeypatch.setattr(backend, "cancel", lambda _job_id: None)
        assert adapter.cancel() is None
        cancelling = adapter.observe()
        assert cancelling.active_job_id == job_id
        assert cancelling.cancel_available is False
        assert cancelling.retry_job_id is cancelling.output_path is None
        assert coordinator.is_closed is False

        backend.complete(job_id)
        _wait_status(coordinator, ExportStatus.CANCELLED)
        cancelled = adapter.observe()
        assert cancelled.active_job_id is None
        assert cancelled.cancel_available is False
        assert cancelled.retry_job_id == job_id
        assert cancelled.output_path is None

        coordinator.close()
        closed = adapter.observe()
        assert (closed.active_job_id, closed.cancel_available, closed.retry_job_id, closed.output_path) == (
            None,
            False,
            None,
            None,
        )
    finally:
        if not coordinator.is_closed:
            coordinator.close()


def test_error_and_completed_observations_use_real_request_and_receipt(
    tmp_path: Path,
) -> None:
    error_coordinator, error_backend, project, timeline_id = _coordinator()
    error_adapter, _ = _adapter(error_coordinator, project, timeline_id)
    completed_coordinator, completed_backend, project2, timeline_id2 = _coordinator()
    completed_adapter, _ = _adapter(completed_coordinator, project2, timeline_id2)
    try:
        assert error_adapter.start(target=tmp_path / "error.mp4", replace_existing=False) is None
        error_job = error_backend.wait_until_running()
        error_backend.fail(error_job, _backend_failure())
        _wait_status(error_coordinator, ExportStatus.ERROR)
        error = error_adapter.observe()
        assert error.active_job_id is error.output_path is None
        assert error.cancel_available is False
        assert error.retry_job_id == error_job

        target = tmp_path / "completed.mp4"
        assert completed_adapter.start(target=target, replace_existing=True) is None
        completed_job = completed_backend.wait_until_running()
        completed_backend.complete(completed_job)
        _wait_status(completed_coordinator, ExportStatus.COMPLETED)
        completed = completed_adapter.observe()
        assert completed.active_job_id is completed.retry_job_id is None
        assert completed.cancel_available is False
        assert completed.output_path == str(target)
    finally:
        error_coordinator.close()
        completed_coordinator.close()


def test_observe_retries_a_public_state_transition_without_false_violation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator, backend, project, timeline_id = _coordinator()
    adapter, _ = _adapter(coordinator, project, timeline_id)
    try:
        target = tmp_path / "transition.mp4"
        assert adapter.start(target=target, replace_existing=False) is None
        job_id = backend.wait_until_running()
        running = _wait_status(coordinator, ExportStatus.RUNNING)
        backend.complete(job_id)
        completed = _wait_status(coordinator, ExportStatus.COMPLETED)
        states = iter((running, completed, completed, completed))
        monkeypatch.setattr(
            ExportCoordinator,
            "state",
            property(lambda _self: next(states)),
        )

        observation = adapter.observe()

        assert observation.active_job_id is observation.retry_job_id is None
        assert observation.cancel_available is False
        assert observation.output_path == str(target)
    finally:
        coordinator.close()


def test_observe_ignores_continuous_progress_changes_beyond_read_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator, backend, project, timeline_id = _coordinator()
    adapter, _ = _adapter(coordinator, project, timeline_id)
    try:
        assert adapter.start(
            target=tmp_path / "continuous-progress.mp4",
            replace_existing=False,
        ) is None
        backend.wait_until_running()
        running = _wait_status(coordinator, ExportStatus.RUNNING)
        progress = running.progress
        assert progress is not None
        state_reads = 0

        def advancing_progress(_self: ExportCoordinator) -> ExportState:
            nonlocal state_reads
            state_reads += 1
            return replace(
                running,
                progress=replace(
                    progress,
                    completed_video_frames=min(
                        state_reads,
                        progress.total_video_frames,
                    ),
                ),
            )

        monkeypatch.setattr(
            ExportCoordinator,
            "state",
            property(advancing_progress),
        )

        observations = tuple(
            adapter.observe()
            for _ in range(product_export._OBSERVATION_READ_LIMIT + 1)
        )

        assert state_reads == 2 * (product_export._OBSERVATION_READ_LIMIT + 1)
        assert all(value.active_job_id == running.job_id for value in observations)
        assert all(value.cancel_available is True for value in observations)
    finally:
        coordinator.close()


@pytest.mark.parametrize("changing_field", ("status", "job_id", "target_path"))
def test_observe_rejects_continuously_changing_semantic_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    changing_field: str,
) -> None:
    coordinator, backend, project, timeline_id = _coordinator()
    adapter, _ = _adapter(coordinator, project, timeline_id)
    try:
        assert adapter.start(
            target=tmp_path / "semantic-change.mp4",
            replace_existing=False,
        ) is None
        backend.wait_until_running()
        running = _wait_status(coordinator, ExportStatus.RUNNING)
        alternate = running
        if changing_field == "status":
            alternate = replace(running, status=ExportStatus.PREFLIGHT)
        elif changing_field == "job_id":
            alternate = replace(running, job_id="different-job")
        else:
            alternate = replace(
                running,
                target_path=str(tmp_path / "different-target.mp4"),
            )
        state_reads = 0

        def changing_semantics(_self: ExportCoordinator) -> ExportState:
            nonlocal state_reads
            state_reads += 1
            return running if state_reads % 2 else alternate

        monkeypatch.setattr(
            ExportCoordinator,
            "state",
            property(changing_semantics),
        )

        with pytest.raises(RuntimeError, match="did not stabilize"):
            adapter.observe()

        assert state_reads == 2 * product_export._OBSERVATION_READ_LIMIT
    finally:
        coordinator.close()


@pytest.mark.parametrize(
    "violation",
    ("relative", "noncanonical", "state_receipt_target", "job", "missing_receipt"),
)
def test_completed_output_rejects_noncanonical_or_mismatched_truth(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    violation: str,
) -> None:
    coordinator, backend, project, timeline_id = _coordinator()
    adapter, _ = _adapter(coordinator, project, timeline_id)
    try:
        target = tmp_path / "canonical.mp4"
        assert adapter.start(target=target, replace_existing=False) is None
        job_id = backend.wait_until_running()
        backend.complete(job_id)
        state = _wait_status(coordinator, ExportStatus.COMPLETED)
        receipt = coordinator.receipt
        assert receipt is not None

        projected_state = state
        projected_receipt = receipt
        if violation == "relative":
            projected_state = replace(state, target_path="relative.mp4")
            projected_receipt = replace(receipt, target_path="relative.mp4")
        elif violation == "noncanonical":
            bad = str(tmp_path / "nested" / ".." / "canonical.mp4")
            projected_state = replace(state, target_path=bad)
            projected_receipt = replace(receipt, target_path=bad)
        elif violation == "state_receipt_target":
            projected_receipt = replace(receipt, target_path=str(tmp_path / "other.mp4"))
        elif violation == "job":
            projected_receipt = replace(receipt, job_id="other-job")
        else:
            projected_receipt = None

        monkeypatch.setattr(
            ExportCoordinator,
            "state",
            property(lambda _self: projected_state),
        )
        monkeypatch.setattr(
            ExportCoordinator,
            "receipt",
            property(lambda _self: projected_receipt),
        )
        with pytest.raises((TypeError, ValueError)):
            adapter.observe()
    finally:
        coordinator.close()


def test_start_reads_exact_canvas_and_passes_target_and_replace_intent(
    tmp_path: Path,
) -> None:
    coordinator, backend, project, timeline_id = _coordinator()
    adapter, canvas = _adapter(
        coordinator,
        project,
        timeline_id,
        selected=_CanvasPreset.PORTRAIT,
    )
    try:
        target = tmp_path / "portrait.mp4"
        assert adapter.start(target=target, replace_existing=True) is None
        backend.wait_until_running()
        request = backend.requests[0]
        assert request.target_path == str(target)
        assert request.replace_existing is True
        assert request.plan.preset.id is ExportPresetId.PORTRAIT_1080P_V0_1
        assert canvas.observe(session_id=adapter.session_id) is not None
    finally:
        coordinator.close()


def test_start_canvas_unselected_stale_and_invalid_are_not_export_requests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator, backend, project, timeline_id = _coordinator()
    adapter, canvas = _adapter(
        coordinator,
        project,
        timeline_id,
        selected=None,
    )
    try:
        error = adapter.start(target=tmp_path / "unselected.mp4", replace_existing=False)
        assert error is not None
        assert (error.owner, error.code, error.phase, error.details) == (
            "export",
            "canvas_unselected",
            "start",
            (),
        )
        assert backend.requests == ()

        canvas.activate_ready_session(session_id="different-session")
        with pytest.raises(ValueError, match="missing or stale"):
            adapter.start(target=tmp_path / "stale.mp4", replace_existing=False)
        assert backend.requests == ()

        monkeypatch.setattr(
            _CanvasSessionState,
            "observe",
            lambda _self, *, session_id: object(),
        )
        with pytest.raises(TypeError, match="Canvas observe"):
            adapter.start(target=tmp_path / "invalid.mp4", replace_existing=False)
        assert backend.requests == ()

        invalid_snapshot = object.__new__(_CanvasSessionSnapshot)
        object.__setattr__(invalid_snapshot, "session_id", adapter.session_id)
        object.__setattr__(invalid_snapshot, "selected_preset", "landscape")
        monkeypatch.setattr(
            _CanvasSessionState,
            "observe",
            lambda _self, *, session_id: invalid_snapshot,
        )
        with pytest.raises(TypeError, match="Canvas preset"):
            adapter.start(target=tmp_path / "wrong-preset.mp4", replace_existing=False)
        assert backend.requests == ()
    finally:
        coordinator.close()


def test_start_maps_immediate_export_error_without_copying_extra_truth(
    tmp_path: Path,
) -> None:
    project = Project.create(name="Empty", project_id="empty-project")
    timeline = project.create_timeline(
        timeline_id="empty-timeline",
        name="Empty",
        edit_rate=FrameRate(25),
    )
    project.set_main_timeline(timeline.id)
    coordinator, backend, _, _ = _coordinator(
        project=project,
        timeline_id=timeline.id,
    )
    adapter, _ = _adapter(coordinator, project, timeline.id)
    try:
        owner_error = adapter.start(
            target=tmp_path / "empty.mp4",
            replace_existing=False,
        )
        export_error = coordinator.state.error
        assert owner_error is not None and export_error is not None
        assert owner_error.owner == "export"
        assert owner_error.code == export_error.code
        assert owner_error.message == export_error.message
        assert owner_error.phase == export_error.phase
        assert owner_error.details == export_error.details
        assert not hasattr(owner_error, "path")
        assert not hasattr(owner_error, "diagnostics")
        assert backend.requests == ()
        assert adapter.observe().retry_job_id is None
    finally:
        coordinator.close()


def test_coordinator_errors_are_mapped_by_operation_and_unknown_errors_propagate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator, backend, project, timeline_id = _coordinator()
    adapter, _ = _adapter(coordinator, project, timeline_id)
    try:
        retry_error = adapter.retry()
        assert retry_error is not None
        assert retry_error.code == ExportCoordinatorErrorCode.RETRY_UNAVAILABLE.value
        assert retry_error.phase == "retry"
        assert retry_error.details == ()

        assert adapter.start(target=tmp_path / "active.mp4", replace_existing=False) is None
        backend.wait_until_running()
        start_error = adapter.start(
            target=tmp_path / "second.mp4",
            replace_existing=False,
        )
        assert start_error is not None
        assert start_error.code == ExportCoordinatorErrorCode.JOB_ACTIVE.value
        assert start_error.phase == "start"

        def coordinator_failure() -> ExportState:
            raise ExportCoordinatorError(
                ExportCoordinatorErrorCode.COORDINATOR_CLOSED,
                "injected coordinator error",
            )

        monkeypatch.setattr(coordinator, "cancel", coordinator_failure)
        cancel_error = adapter.cancel()
        assert cancel_error is not None
        assert cancel_error.code == ExportCoordinatorErrorCode.COORDINATOR_CLOSED.value
        assert cancel_error.message == "injected coordinator error"
        assert cancel_error.phase == "cancel"

        def unknown_failure() -> ExportState:
            raise LookupError("unknown owner failure")

        monkeypatch.setattr(coordinator, "retry", unknown_failure)
        with pytest.raises(LookupError, match="unknown owner failure"):
            adapter.retry()
    finally:
        coordinator.close()


def test_retry_reuses_frozen_landscape_request_without_observing_canvas(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator, backend, project, timeline_id = _coordinator()
    adapter, canvas = _adapter(coordinator, project, timeline_id)
    try:
        assert adapter.start(target=tmp_path / "retry.mp4", replace_existing=False) is None
        first_job = backend.wait_until_running()
        backend.fail(first_job, _backend_failure("first attempt failed"))
        _wait_status(coordinator, ExportStatus.ERROR)
        first_request = backend.requests[0]
        assert first_request.plan.preset.id is ExportPresetId.LANDSCAPE_1080P_V0_1

        canvas.select(
            session_id=adapter.session_id,
            preset=_CanvasPreset.PORTRAIT,
        )
        observe_calls = 0
        original_observe = _CanvasSessionState.observe

        def count_observe(self, *, session_id):  # type: ignore[no-untyped-def]
            nonlocal observe_calls
            observe_calls += 1
            return original_observe(self, session_id=session_id)

        monkeypatch.setattr(_CanvasSessionState, "observe", count_observe)
        assert adapter.retry() is None
        second_job = backend.wait_until_running()
        assert second_job != first_job
        second_request = backend.requests[1]
        assert observe_calls == 0
        assert second_request.plan is first_request.plan
        assert second_request.spec is first_request.spec
        assert second_request.target_path == first_request.target_path
        assert second_request.replace_existing is first_request.replace_existing
        assert second_request.plan.preset.id is ExportPresetId.LANDSCAPE_1080P_V0_1
    finally:
        coordinator.close()


def test_adapter_has_no_close_or_qt_pyav_dependency_and_stays_private() -> None:
    source_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "_product_export.py"
    )
    source = source_path.read_text(encoding="utf-8")

    assert "close" not in _CommandExportAdapter.__dict__
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    assert "_CommandExportAdapter" not in qt.__all__
    assert not hasattr(qt, "_CommandExportAdapter")
    for forbidden in (
        "PySide6",
        "PyAV",
        "QWidget",
        "QComboBox",
        "ExportPanel",
        "QtExportController",
    ):
        assert forbidden not in source


def test_staged_attach_and_binding_publish_same_owners_and_document_closes_children(
    tmp_path: Path,
) -> None:
    del tmp_path
    session, _ = _ready_session(source_name="product-export-staged.movix")
    provider, _ = _provider(session)
    initial = provider.resolve()
    state = session.state
    project = session.current_project
    assert initial.timeline_editing is not None
    assert project is not None
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    canvas = _CanvasSessionState()
    canvas.activate_ready_session(session_id=state.session_id)
    canvas.select(session_id=state.session_id, preset=_CanvasPreset.LANDSCAPE)
    preview = _preview_for(session)
    coordinator, _, _, _ = _coordinator(
        project=project,
        timeline_id=state.timeline_id,
    )
    adapter = _CommandExportAdapter(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
        coordinator=coordinator,
        canvas_state=canvas,
    )

    bad_adapter = _CommandExportAdapter(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id="wrong-timeline",
        coordinator=coordinator,
        canvas_state=canvas,
    )
    before_bundle = provider._bundle  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="timeline_id"):
        provider._bind_runtime(  # type: ignore[attr-defined]
            session_id=state.session_id,
            preview=preview,
            export=bad_adapter,
        )
    assert provider._bundle is before_bundle  # type: ignore[attr-defined]
    assert initial.timeline_editing.av_preview is None
    assert preview.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.is_closed is False

    before_attach = session.state
    with pytest.raises(DocumentSessionError) as adapter_child:
        session.attach_child_coordinators(
            session_id=state.session_id,
            export=adapter,  # type: ignore[arg-type]
        )
    assert adapter_child.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert provider._bundle is before_bundle  # type: ignore[attr-defined]
    assert coordinator.is_closed is False

    attached = session.attach_child_coordinators(
        session_id=state.session_id,
        export=coordinator,
        preview=preview,
    )
    assert attached.state_revision == before_attach.state_revision + 1
    provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=state.session_id,
        preview=preview,
        export=adapter,
    )
    after_binding = session.state
    resolved = provider.resolve()
    assert after_binding == attached
    assert resolved.preview is preview
    assert resolved.export is adapter
    assert resolved.timeline_editing is initial.timeline_editing
    assert resolved.timeline_editing.av_preview is preview
    assert "close" not in _CommandExportAdapter.__dict__

    with pytest.raises(DocumentSessionError) as duplicate:
        session.attach_child_coordinators(
            session_id=state.session_id,
            export=coordinator,
            preview=preview,
        )
    assert duplicate.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert duplicate.value.details == (("child_kinds", "export,preview"),)
    assert coordinator.is_closed is False

    session.close_project(CloseProjectRequest())
    terminal = provider.resolve()
    assert coordinator.is_closed is True
    assert preview.state.playback_status is PlaybackStatus.CLOSED
    assert terminal.preview is terminal.export is None
    assert provider._bundle is None  # type: ignore[attr-defined]


def test_stale_attach_and_post_attach_binding_failure_never_publish_or_close(
) -> None:
    session, _ = _ready_session(source_name="product-export-stale.movix")
    provider, _ = _provider(session)
    provider.resolve()
    state = session.state
    project = session.current_project
    assert project is not None
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    preview = _preview_for(session)
    coordinator, _, _, _ = _coordinator(project=project, timeline_id=state.timeline_id)
    canvas = _CanvasSessionState()
    canvas.activate_ready_session(session_id=state.session_id)
    adapter = _CommandExportAdapter(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id="wrong-timeline",
        coordinator=coordinator,
        canvas_state=canvas,
    )
    bundle = provider._bundle  # type: ignore[attr-defined]

    with pytest.raises(DocumentSessionError) as stale:
        session.attach_child_coordinators(
            session_id="stale-session",
            export=coordinator,
            preview=preview,
        )
    assert stale.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert coordinator.is_closed is False
    assert preview.state.playback_status is PlaybackStatus.PAUSED

    session.attach_child_coordinators(
        session_id=state.session_id,
        export=coordinator,
        preview=preview,
    )
    with pytest.raises(ValueError, match="timeline_id"):
        provider._bind_runtime(  # type: ignore[attr-defined]
            session_id=state.session_id,
            preview=preview,
            export=adapter,
        )
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert coordinator.is_closed is False
    assert preview.state.playback_status is PlaybackStatus.PAUSED

    session.close_project(CloseProjectRequest())
    provider.resolve()
    assert coordinator.is_closed is True
    assert preview.state.playback_status is PlaybackStatus.CLOSED
