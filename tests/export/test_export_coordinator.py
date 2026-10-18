from __future__ import annotations

from pathlib import Path
from threading import Event, enumerate as enumerate_threads
from time import monotonic, sleep

import pytest

from movix.app import TimelineEditCoordinator
from movix.core import (
    ContainerStreamBinding,
    FrameRate,
    LocalFileObservation,
    LocalFileType,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportCleanupCode,
    ExportCoordinator,
    ExportCoordinatorError,
    ExportCoordinatorErrorCode,
    ExportCallbacks,
    ExportPhase,
    ExportPresetId,
    ExportStatus,
    FakeExportBackend,
    LIBX264_REFERENCE_V1,
    PyAVExportBackend,
    STANDARD_H264_SDR_V1,
    observe_local_file,
)
from movix.ui import MoveClipIntent
from movix.editing import ProjectEditStatus
from movix.program import ProgramEvaluationSuccess

from tests.app.test_track_add_remove import stage_session
from tests.core.support import (
    insert_media_clip,
    make_empty_project,
)
from tests.export.backend_support import MEDIA_ROOT, make_backend_project
from tests.export.support import make_export_program, make_export_scenario


def test_fake_backend_start_progress_completed_and_close() -> None:
    coordinator, backend, program = _coordinator()
    started = coordinator.start(
        program=program,
        target_path="complete.mp4",
        target_observation=_observation("complete.mp4", existed=False),
    )
    job_id = backend.wait_until_running()

    backend.emit_progress(
        job_id,
        completed_video_frames=25,
        completed_audio_frames=48_000,
    )
    progress = coordinator.state.progress
    assert started.job_id == job_id
    assert coordinator.state.status is ExportStatus.RUNNING
    assert progress is not None
    assert progress.completed_video_frames == 25
    assert progress.completed_audio_frames == 48_000
    assert progress.rendered_through == Time.seconds(1)
    assert progress.fraction_completed == pytest.approx(0.5)

    backend.complete(job_id)
    completed = coordinator.wait_for_terminal(timeout=2)
    assert completed.status is ExportStatus.COMPLETED
    assert completed.progress is not None
    assert completed.progress.fraction_completed == 1
    assert not coordinator.has_active_job
    assert coordinator.receipt is not None
    assert coordinator.retained_worker_count == 0
    assert coordinator._backend_phases == {}
    assert coordinator.close().status is ExportStatus.CLOSED
    assert backend.is_closed
    assert backend.retained_job_count == 0


def test_source_target_rejected_before_worker_submission(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source must remain unchanged")
    project, timeline_id = make_backend_project(media_name=str(source))
    backend = FakeExportBackend()
    coordinator = ExportCoordinator(
        backend=backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    try:
        state = coordinator.start(
            program=make_export_program(project, timeline_id),
            target_path=str(source),
            target_observation=observe_local_file(source),
        )
        assert state.status is ExportStatus.ERROR
        assert state.error is not None
        assert state.error.code == "export_target_invalid"
        assert backend.requests == ()
        assert source.read_bytes() == b"source must remain unchanged"
    finally:
        coordinator.close()


def test_only_one_active_job_is_allowed() -> None:
    coordinator, backend, program = _coordinator()
    coordinator.start(
        program=program,
        target_path="first.mp4",
        target_observation=_observation("first.mp4", existed=False),
    )
    backend.wait_until_running()

    with pytest.raises(ExportCoordinatorError) as captured:
        coordinator.start(
            program=program,
            target_path="second.mp4",
            target_observation=_observation("second.mp4", existed=False),
        )

    assert captured.value.code is ExportCoordinatorErrorCode.JOB_ACTIVE
    assert len(backend.requests) == 1
    coordinator.close()


def test_has_active_job_tracks_preflight_running_cancelling_and_terminal_states(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator, backend, program = _coordinator()
    assert coordinator.state.status is ExportStatus.IDLE
    assert not coordinator.has_active_job

    started = coordinator.start(
        program=program,
        target_path="active-lifecycle.mp4",
        target_observation=_observation("active-lifecycle.mp4", existed=False),
    )
    assert started.status is ExportStatus.PREFLIGHT
    assert coordinator.has_active_job

    job_id = backend.wait_until_running()
    deadline = monotonic() + 2
    while coordinator.state.status is not ExportStatus.RUNNING:
        if monotonic() >= deadline:
            raise TimeoutError("export coordinator did not publish RUNNING")
        sleep(0.001)
    assert coordinator.state.status is ExportStatus.RUNNING
    assert coordinator.has_active_job

    monkeypatch.setattr(backend, "cancel", lambda _job_id: None)
    cancelling = coordinator.cancel()
    assert cancelling.status is ExportStatus.CANCELLING
    assert coordinator.has_active_job

    backend.complete(job_id)
    cancelled = coordinator.wait_for_terminal(timeout=2)
    assert cancelled.status is ExportStatus.CANCELLED
    assert not coordinator.has_active_job

    closed = coordinator.close()
    assert closed.status is ExportStatus.CLOSED
    assert not coordinator.has_active_job


def test_cancel_retry_uses_new_identity_and_same_immutable_request_semantics() -> None:
    coordinator, backend, program = _coordinator()
    first = coordinator.start(
        program=program,
        target_path="retry.mp4",
        target_observation=_observation("retry.mp4", existed=False),
    )
    first_id = backend.wait_until_running()
    first_plan = backend.requests[0].plan

    cancelling = coordinator.cancel()
    cancelled = coordinator.wait_for_terminal(timeout=2)
    assert cancelling.status in (ExportStatus.CANCELLING, ExportStatus.CANCELLED)
    assert cancelled.status is ExportStatus.CANCELLED
    assert cancelled.error is not None
    assert cancelled.error.code == "export_cancelled"
    assert coordinator._backend_phases == {}

    retried = coordinator.retry(_observation("retry.mp4", existed=False))
    second_id = backend.wait_until_running()
    assert retried.job_id == second_id
    assert second_id != first_id == first.job_id
    assert backend.requests[1].plan is first_plan
    assert set(coordinator._backend_phases) == {second_id}
    backend.complete(second_id)
    assert coordinator.wait_for_terminal(timeout=2).status is ExportStatus.COMPLETED
    assert coordinator._backend_phases == {}
    coordinator.close()


def test_stale_progress_error_and_finished_events_are_discarded() -> None:
    coordinator, backend, program = _coordinator()
    first = coordinator.start(
        program=program,
        target_path="first.mp4",
        target_observation=_observation("first.mp4", existed=False),
    )
    first_id = backend.wait_until_running()
    backend.complete(first_id)
    coordinator.wait_for_terminal(timeout=2)
    old_receipt = coordinator.receipt
    assert old_receipt is not None

    second = coordinator.start(
        program=program,
        target_path="second.mp4",
        target_observation=_observation("second.mp4", existed=False),
    )
    second_id = backend.wait_until_running()
    current = coordinator.state
    stale_error = ExportBackendError(
        ExportBackendErrorCode.MEDIA_OFFLINE,
        "stale",
        ExportPhase.PREFLIGHT,
    )

    assert coordinator.accept_progress(first.job_id, 1, 1) is current
    assert coordinator.accept_error(first.job_id, stale_error) is current
    assert coordinator.accept_completed(first.job_id, old_receipt) is current
    assert coordinator.state.job_id == second.job_id == second_id
    backend.complete(second_id)
    coordinator.wait_for_terminal(timeout=2)
    coordinator.close()


def test_backend_diagnostics_observer_filters_typed_cancel_and_stale_events() -> None:
    coordinator, backend, program = _coordinator()
    observed = []
    coordinator._bind_backend_diagnostics_observer(
        lambda **fields: observed.append(fields)
    )

    first = coordinator.start(
        program=program,
        target_path="diagnostic-first.mp4",
        target_observation=_observation("diagnostic-first.mp4", existed=False),
    )
    first_id = backend.wait_until_running()
    typed = ExportBackendError(
        ExportBackendErrorCode.MEDIA_OFFLINE,
        "provider raw text",
        ExportPhase.PREFLIGHT,
        diagnostics=("provider raw diagnostics",),
    )
    backend.fail(first_id, typed)
    terminal = coordinator.wait_for_terminal(timeout=2)

    assert terminal.status is ExportStatus.ERROR
    assert len(observed) == 1
    assert observed[0]["error"] is typed
    assert observed[0]["exception"] is None
    assert observed[0]["late_discarded"] is False
    assert set(coordinator._backend_phases) == {first_id}

    second = coordinator.start(
        program=program,
        target_path="diagnostic-second.mp4",
        target_observation=_observation("diagnostic-second.mp4", existed=False),
    )
    second_id = backend.wait_until_running()
    assert set(coordinator._backend_phases) == {second_id}
    coordinator.accept_error(
        first.job_id,
        ExportBackendError(
            ExportBackendErrorCode.MEDIA_CHANGED,
            "stale provider text",
            ExportPhase.PREFLIGHT,
        ),
    )
    assert len(observed) == 1

    coordinator.cancel()
    cancelled = coordinator.wait_for_terminal(timeout=2)
    assert cancelled.status is ExportStatus.CANCELLED
    assert second_id == second.job_id
    assert len(observed) == 1
    assert coordinator._backend_phases == {}
    coordinator.close()


def test_backend_diagnostics_observer_keeps_unknown_exception_transient_and_marks_late() -> None:
    wait_timeout = 10.0

    class _RaisingBackend:
        def __init__(self, *, block: bool) -> None:
            self.started = Event()
            self.release = Event()
            self.raised = Event()
            self.block = block
            self.closed = False

        def run(self, _request, callbacks):
            callbacks.phase_changed(ExportPhase.RENDER)
            self.started.set()
            if self.block:
                assert self.release.wait(wait_timeout)
            self.raised.set()
            raise RuntimeError("BACKEND_RAW_PROVIDER_TEXT")

        def cancel(self, _job_id: str) -> None:
            return None

        def close(self) -> None:
            self.closed = True

    scenario = make_export_scenario()
    program = make_export_program(scenario.project, scenario.timeline_id)

    current_backend = _RaisingBackend(block=False)
    current = ExportCoordinator(
        backend=current_backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    current_observed = []
    current._bind_backend_diagnostics_observer(
        lambda **fields: current_observed.append(fields)
    )
    current.start(
        program=program,
        target_path="diagnostic-current.mp4",
        target_observation=_observation("diagnostic-current.mp4", existed=False),
    )
    assert current_backend.started.wait(wait_timeout)
    assert current_backend.raised.wait(wait_timeout)
    current_state = current.wait_for_terminal(timeout=wait_timeout)
    assert current_state.status is ExportStatus.ERROR
    assert current_state.error is not None
    assert current_state.error.code == "export_backend_unexpected"
    assert current_state.error.diagnostics == ()
    assert len(current_observed) == 1
    assert current_observed[0]["error"] is None
    assert isinstance(current_observed[0]["exception"], RuntimeError)
    assert current_observed[0]["late_discarded"] is False
    current.close()

    late_backend = _RaisingBackend(block=True)
    late = ExportCoordinator(
        backend=late_backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    late_observed = []
    late._bind_backend_diagnostics_observer(
        lambda **fields: late_observed.append(fields)
    )
    started = late.start(
        program=program,
        target_path="diagnostic-late.mp4",
        target_observation=_observation("diagnostic-late.mp4", existed=False),
    )
    assert late_backend.started.wait(wait_timeout)
    terminal = late.accept_error(
        started.job_id,
        ExportBackendError(
            ExportBackendErrorCode.MEDIA_OFFLINE,
            "terminal typed failure",
            ExportPhase.PREFLIGHT,
        ),
    )
    assert terminal.status is ExportStatus.ERROR
    assert len(late_observed) == 1
    assert set(late._backend_phases) == {started.job_id}
    late_backend.release.set()
    assert late_backend.raised.wait(wait_timeout)
    completed = late.wait_for_terminal(timeout=wait_timeout)

    assert completed.status is ExportStatus.ERROR
    assert completed.error is not None
    assert completed.error.code == "media_offline"
    assert not late.has_active_job
    assert late.receipt is None
    assert len(late_observed) == 2
    assert late_observed[1]["error"] is None
    assert isinstance(late_observed[1]["exception"], RuntimeError)
    assert late_observed[1]["late_discarded"] is True
    assert late._backend_phases == {}
    late_request = late.last_request
    assert late_request is not None
    late._accept_unexpected_backend_exception(
        late_request,
        Event(),
        RuntimeError("retired late exception"),
    )
    assert len(late_observed) == 2
    late.close()


def test_structured_backend_error_is_retryable_without_project_mutation() -> None:
    scenario = make_export_scenario()
    before = create_project_semantic_snapshot(scenario.project)
    coordinator, backend, program = _coordinator(
        project=scenario.project,
        timeline_id=scenario.timeline_id,
    )
    state = coordinator.start(
        program=program,
        target_path="offline.mp4",
        target_observation=_observation("offline.mp4", existed=False),
    )
    job_id = backend.wait_until_running()
    backend.fail(
        job_id,
        ExportBackendError(
            ExportBackendErrorCode.MEDIA_OFFLINE,
            "source is offline",
            ExportPhase.PREFLIGHT,
            path="source.mp4",
        ),
    )
    failed = coordinator.wait_for_terminal(timeout=2)

    assert state.job_id == job_id
    assert failed.status is ExportStatus.ERROR
    assert failed.error is not None
    assert failed.error.code == "media_offline"
    assert failed.error.phase == "preflight"
    assert failed.error.retryable
    assert create_project_semantic_snapshot(scenario.project) == before
    coordinator.close()


def test_edit_undo_redo_during_export_do_not_change_started_plan() -> None:
    scenario = make_export_scenario()
    _, session = stage_session(project=scenario.project, suffix="export")
    editing = TimelineEditCoordinator(
        project_session=session,
    )
    coordinator, backend, program = _coordinator(
        project=scenario.project,
        timeline_id=scenario.timeline_id,
    )
    coordinator.start(
        program=program,
        target_path="snapshot.mp4",
        target_observation=_observation("snapshot.mp4", existed=False),
    )
    job_id = backend.wait_until_running()
    started_plan = backend.requests[0].plan
    started_duration = started_plan.timeline_duration

    moved = editing.move_clip(
        clip_id="video-left",
        target_track_id=scenario.video_track_id,
        at=Time.seconds(1),
    )
    undone = session.undo_editing(expected=session.observe().editing.version)
    redone = session.redo_editing(expected=session.observe().editing.version)

    assert all(
        result.status is ProjectEditStatus.COMMITTED
        for result in (moved, undone, redone)
    )
    assert session.observe().state.is_dirty
    assert started_plan.timeline_duration == started_duration == Time.seconds(2)
    assert backend.requests[0].plan is started_plan
    observed = session.observe().project
    assert observed is not None
    assert observed.timeline.duration == Time.seconds(3)
    backend.complete(job_id)
    assert coordinator.wait_for_terminal(timeout=2).status is ExportStatus.COMPLETED
    assert session.observe().state.is_dirty
    coordinator.close()


def test_long_timeline_keeps_one_segment_one_progress_and_one_worker() -> None:
    project, timeline_id = _long_project()
    coordinator, backend, program = _coordinator(
        project=project,
        timeline_id=timeline_id,
    )
    coordinator.start(
        program=program,
        target_path="long.mp4",
        target_observation=_observation("long.mp4", existed=False),
    )
    job_id = backend.wait_until_running()
    request = backend.requests[0]

    assert request.plan.video_frame_count == 20_000
    assert len(request.plan.segments) == 1
    assert coordinator.state.progress is not None
    assert len(coordinator.state.progress.__dataclass_fields__) == 5
    assert coordinator.retained_worker_count == 1
    coordinator.cancel()
    assert coordinator.wait_for_terminal(timeout=2).status is ExportStatus.CANCELLED
    assert coordinator.retained_worker_count == 0
    coordinator.close()


def test_confirmed_existing_target_reaches_backend(tmp_path: Path) -> None:
    coordinator, backend, program = _coordinator()
    target = tmp_path / "existing.mp4"
    target.write_bytes(b"confirmed")
    state = coordinator.start(
        program=program,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )
    job_id = backend.wait_until_running()
    assert state.job_id == job_id
    assert coordinator.last_request is not None
    assert backend.requests[0].target_observation.existed
    assert target.read_bytes() == b"confirmed"
    backend.complete(job_id)
    assert coordinator.wait_for_terminal(timeout=2).status is ExportStatus.COMPLETED
    coordinator.close()


def test_rapid_start_cancel_close_releases_worker_thread_and_job_refs() -> None:
    baseline = {
        thread.ident
        for thread in enumerate_threads()
        if thread.name.startswith("movix-export")
    }
    for index in range(12):
        coordinator, backend, program = _coordinator()
        coordinator.start(
            program=program,
            target_path=f"rapid-{index}.mp4",
            target_observation=_observation(f"rapid-{index}.mp4", existed=False),
        )
        backend.wait_until_running()
        coordinator.cancel()
        closed = coordinator.close()
        assert closed.status is ExportStatus.CLOSED
        assert coordinator.retained_worker_count == 0
        assert backend.retained_job_count == 0
    remaining = {
        thread.ident
        for thread in enumerate_threads()
        if thread.name.startswith("movix-export")
    }
    assert remaining <= baseline


def test_real_backend_coordinator_exports_and_reopens_verified_mp4(tmp_path) -> None:
    av = pytest.importorskip("av", reason="PyAV is required by the export extra")
    project, timeline_id = make_backend_project(duration=Time(1, 25))
    program = make_export_program(project, timeline_id)
    backend = _RecordingPyAVBackend()
    coordinator = ExportCoordinator(
        backend=backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    target = tmp_path / "coordinator.mp4"
    coordinator.start(
        program=program,
        target_path=str(target),
        target_observation=_observation(str(target), existed=False),
    )

    completed = coordinator.wait_for_terminal(timeout=60)
    assert completed.status is ExportStatus.COMPLETED
    assert target.is_file()
    assert coordinator.receipt is not None
    assert coordinator.receipt.validation.decoded_video_frame_count == 1
    assert backend.phases == [
        ExportPhase.RESOLVE,
        ExportPhase.PREFLIGHT,
        ExportPhase.RENDER,
        ExportPhase.FLUSH,
        ExportPhase.VERIFY,
        ExportPhase.PUBLISH,
    ]
    assert backend.progress_events[-1] == (1, 1_920)
    with av.open(str(target), mode="r") as container:
        assert len(container.streams.video) == 1
        assert len(container.streams.audio) == 1
        assert container.streams.video[0].width == 1920
        assert container.streams.video[0].height == 1080
    coordinator.close()


class _RecordingPyAVBackend:
    def __init__(self) -> None:
        self._delegate = PyAVExportBackend()
        self.phases: list[ExportPhase] = []
        self.progress_events: list[tuple[int, int]] = []

    def run(self, request, callbacks):
        def phase_changed(phase: ExportPhase) -> None:
            self.phases.append(phase)
            callbacks.phase_changed(phase)

        def progress(video: int, audio: int) -> None:
            self.progress_events.append((video, audio))
            callbacks.progress(video, audio)

        return self._delegate.run(
            request,
            ExportCallbacks(callbacks.cancelled, phase_changed, progress),
        )

    def cancel(self, job_id: str) -> None:
        self._delegate.cancel(job_id)

    def close(self) -> None:
        self._delegate.close()


def _observation(
    path: str,
    *,
    existed: bool,
) -> LocalFileObservation:
    resolved = Path(path).resolve()
    if existed:
        return observe_local_file(resolved)
    return LocalFileObservation(str(resolved), LocalFileType.MISSING)


def _coordinator(
    *,
    project: object | None = None,
    timeline_id: str | None = None,
) -> tuple[ExportCoordinator, FakeExportBackend, ProgramEvaluationSuccess]:
    if project is None:
        scenario = make_export_scenario()
        project = scenario.project
        timeline_id = scenario.timeline_id
    assert timeline_id is not None
    backend = FakeExportBackend(auto_complete=False)
    coordinator = ExportCoordinator(
        backend=backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    return coordinator, backend, make_export_program(project, timeline_id)


def _long_project() -> tuple[object, str]:
    project = make_empty_project(
        name="Long",
        project_id="long-project",
        edit_rate=FrameRate(25),
    )
    asset = project.add_asset(
        asset_id="asset-long",
        name="Long source",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/long.mp4"
        ),
        streams=(
            VideoStream(
                id="video-long",
                duration=Time.seconds(800),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
    )
    timeline = project.timeline
    track = project.edit_timeline(timeline.id).add_track(
        track_id="v1",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    _editor = project.edit_timeline(timeline.id)
    insert_media_clip(
        _editor,
        project,
        track_id=track.id,
        clip_id="video-long",
        asset_id=asset.id,
        stream_id="video-long",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(800)),
    )
    return project, timeline.id


def test_retry_validates_frozen_target_before_worker_submit(
    tmp_path: Path,
) -> None:
    coordinator, backend, program = _coordinator()
    target = tmp_path / "retry-guard.mp4"
    first = coordinator.start(
        program=program,
        target_path=str(target),
        target_observation=_observation(str(target), existed=False),
    )
    job_id = backend.wait_until_running()
    backend.fail(
        job_id,
        ExportBackendError(
            ExportBackendErrorCode.MEDIA_OFFLINE,
            "source offline",
            ExportPhase.PREFLIGHT,
            path=str(target),
        ),
    )
    assert coordinator.wait_for_terminal(timeout=2).status is ExportStatus.ERROR
    requests_before = len(backend.requests)
    frozen = coordinator.last_request
    assert frozen is not None

    target.mkdir()
    existing_state = coordinator.retry(observe_local_file(target))
    assert existing_state.status is ExportStatus.ERROR
    assert existing_state.error is not None
    assert existing_state.error.code == "export_target_invalid"
    assert len(backend.requests) == requests_before
    assert coordinator.last_request is frozen
    assert not coordinator.has_active_job
    assert target.is_dir()

    target.rmdir()
    target.write_bytes(b"confirmed-existing")
    confirmed = observe_local_file(target)
    target.write_bytes(b"changed-after-confirmation-with-different-length")
    stale_state = coordinator.retry(confirmed)
    assert stale_state.status is ExportStatus.ERROR
    assert stale_state.error is not None
    assert stale_state.error.code == "export_target_stale"
    assert len(backend.requests) == requests_before
    assert coordinator.last_request is frozen
    assert target.read_bytes() == b"changed-after-confirmation-with-different-length"

    target.unlink()
    missing_state = coordinator.retry(observe_local_file(target))
    retried_job = backend.wait_until_running()
    assert missing_state.job_id == retried_job
    assert retried_job != first.job_id
    assert len(backend.requests) == requests_before + 1
    assert coordinator.last_request is not frozen
    backend.complete(retried_job)
    assert (
        coordinator.wait_for_terminal(timeout=2).status
        is ExportStatus.COMPLETED
    )
    coordinator.close()


def test_unexpected_backend_exception_preserves_typed_cleanup_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    project, timeline_id = make_backend_project(duration=Time(1, 5))
    program = make_export_program(project, timeline_id)
    coordinator = ExportCoordinator(
        backend=PyAVExportBackend(),
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    target = (tmp_path / "unexpected.mp4").resolve()
    observation = LocalFileObservation(str(target), LocalFileType.MISSING)

    def boom(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise RuntimeError("synthetic backend crash")

    monkeypatch.setattr(implementation, "_write_output", boom)

    real_unlink = Path.unlink

    def refuse(self: Path, *args: object, **kwargs: object):
        name = self.name
        if name.startswith(".unexpected.mp4.movix-") and name.endswith(
            ".tmp.mp4"
        ):
            raise PermissionError("locked")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse)

    coordinator.start(
        program=program,
        target_path=str(target),
        target_observation=observation,
    )
    terminal = coordinator.wait_for_terminal(timeout=60)

    assert terminal.status is ExportStatus.ERROR
    assert terminal.error is not None
    assert terminal.error.code == "export_backend_unexpected"
    assert terminal.error.diagnostics == ()
    report = terminal.error.publication
    assert report is not None
    assert report.target_preserved
    assert not report.temporary_cleaned
    assert report.unpublished_output_path is not None
    failures = report.cleanup_failures
    assert len(failures) == 1
    assert failures[0].cleanup_code is (
        ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED
    )
    assert failures[0].path == report.unpublished_output_path
    assert not target.exists()
    coordinator.close()
