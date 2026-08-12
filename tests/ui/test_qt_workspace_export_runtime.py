from __future__ import annotations

import time

from PySide6.QtWidgets import QApplication, QWidget

import movix.media.observation_owner as observation_owner
from movix.app import ExportStartCommandPayload
from movix.export import ExportStatus, FakeExportBackend
from movix.media import MediaObservationOwner
from movix.ui.qt import ExportPanel
from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

from tests.app.test_project_session_foundation import stage_session
from tests.preflight.expected_media_support import observed, project_with_video


def _app() -> QApplication:
    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _wait_until(predicate, *, timeout: float = 3.0) -> None:
    app = _app()
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Export admission")
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()


def _runtime(tmp_path):
    parent = QWidget()
    project, _value = project_with_video(
        project_id="export-runtime-project",
        expected_baseline=None,
    )
    _project, session = stage_session(suffix="export-runtime", project=project)
    backend = FakeExportBackend(auto_complete=False)
    owner = MediaObservationOwner()
    panel = ExportPanel(parent)
    runtime = _WorkspaceExportRuntime(
        tab_id="tab-export-runtime",
        session_id="session-export-runtime",
        runtime_id="runtime-export-runtime",
        runtime_generation=0,
        project=project,
        project_revision=0,
        session=session,
        project_path=(tmp_path / "project.movix").resolve(),
        panel=panel,
        parent=parent,
        command_callback=lambda _command_id: None,
        observation_callback=lambda *_args: True,
        observation_owner=owner,
        backend=backend,
    )
    return parent, project, runtime, backend, owner


def test_worker_failure_blocks_without_backend_request(tmp_path, monkeypatch) -> None:
    _app()
    import movix.ui.qt._workspace_export as workspace_export

    preflight_calls = []
    original_preflight = workspace_export.evaluate_export_program_preflight

    def record_preflight(*args, **kwargs):
        preflight_calls.append((args, kwargs))
        return original_preflight(*args, **kwargs)

    monkeypatch.setattr(
        workspace_export,
        "evaluate_export_program_preflight",
        record_preflight,
    )
    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("probe failed")
        ),
    )
    parent, _project, runtime, backend, owner = _runtime(tmp_path)

    _observation, job_id, error = runtime.start_export(
        ExportStartCommandPayload((tmp_path / "blocked.mp4").resolve(), False)
    )

    assert job_id is None
    assert error is not None
    assert error.phase == "preflight"
    assert error.code == "worker_failed"
    assert preflight_calls == []
    assert backend.requests == ()
    assert runtime.coordinator.state.status is ExportStatus.IDLE
    runtime.close()
    owner.close()
    parent.deleteLater()


def test_preview_worker_failure_blocks_before_preflight_or_decoder(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    import movix.ui.qt._workspace_preview as workspace_preview

    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt._workspace_preview import _WorkspacePreviewRuntime

    preflight_calls = []

    def record_preflight(*args, **kwargs):
        preflight_calls.append((args, kwargs))
        raise AssertionError("worker failure must not enter Preview preflight")

    monkeypatch.setattr(
        workspace_preview,
        "evaluate_preview_program_preflight",
        record_preflight,
    )
    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("probe failed")
        ),
    )
    project, session = stage_session(
        suffix="preview-runtime",
        project=project_with_video(
            project_id="preview-runtime-project",
            expected_baseline=None,
        )[0],
    )
    parent = QWidget()
    panel = ReferencePreviewPanel(parent)
    owner = MediaObservationOwner()
    observations = []
    runtime = _WorkspacePreviewRuntime(
        tab_id="tab-preview-runtime",
        session_id=session.session_id,
        runtime_id="runtime-preview-runtime",
        runtime_generation=0,
        project=project,
        project_revision=0,
        session=session,
        project_path=(tmp_path / "project.movix").resolve(),
        panel=panel,
        parent=parent,
        transport_callback=lambda _command_id: None,
        seek_callback=lambda _at: None,
        observation_callback=observations.append,
        observation_owner=owner,
    )

    _wait_until(
        lambda: (
            runtime._blocked_state is not None
            and runtime._state.error is not None
            and runtime._state.error.code == "worker_failed"
        )
    )
    assert runtime._state.error is not None
    assert runtime._state.error.code == "worker_failed"
    assert runtime.coordinator is None
    assert runtime._video_decoder is None
    assert preflight_calls == []
    runtime.close()
    owner.close()
    parent.deleteLater()


def test_final_ready_admission_precedes_target_validation_and_backend_submit(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    project_holder = {}

    def observe_ready(asset_id, _target, *, location, **_kwargs):
        return observed(project_holder["asset"])

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)
    target = (tmp_path / "existing.mp4").resolve()
    target.write_bytes(b"existing")
    parent, _project, runtime, backend, owner = _runtime(tmp_path)
    project_holder["asset"] = _project.get_asset("asset-1")

    _observation, job_id, error = runtime.start_export(
        ExportStartCommandPayload(target, False)
    )

    assert job_id is None
    assert error is not None and error.code == "export_target_exists"
    assert backend.requests == ()
    assert target.read_bytes() == b"existing"
    runtime.close()
    owner.close()
    parent.deleteLater()


def test_ready_batch_allows_export_and_binds_one_backend_request(tmp_path, monkeypatch) -> None:
    _app()
    project_holder = {}

    def observe_ready(asset_id, _target, *, location, **_kwargs):
        return observed(project_holder["asset"])

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    project_holder["asset"] = project.get_asset("asset-1")
    target = (tmp_path / "ready.mp4").resolve()

    _observation, job_id, error = runtime.start_export(
        ExportStartCommandPayload(target, False)
    )

    assert error is None
    assert job_id is not None
    assert len(backend.requests) == 1
    assert runtime.coordinator.state.status is ExportStatus.RUNNING
    backend.complete(job_id)
    _wait_until(lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED)
    runtime.close()
    owner.close()
    parent.deleteLater()
