from __future__ import annotations

import ast
import time
import threading
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QWidget

import movix.media.observation_owner as observation_owner
from movix.app import ExportStartCommandPayload
from movix.core import (
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    FrameRate,
    MediaValidationFailure,
    MediaValidationRecord,
    MediaValidationState,
    PhysicalStreamSignature,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._clip import Clip, ClipCompositing, VideoElement
from movix.export import (
    ExportArtifact,
    ExportArtifactKind,
    ExportBackendError,
    ExportBackendErrorCode,
    ExportCleanupCode,
    ExportPhase,
    ExportPublicationReport,
    ExportStatus,
    FakeExportBackend,
    observe_local_file,
)
from movix.media import (
    AssetUnavailableMedia,
    CadenceProbeMode,
    MediaObservationOwner,
    MediaObservationOutcome,
    MediaObservationReason,
    local_media_target,
)
from movix.ui.qt import ExportPanel
from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

from tests.app.test_track_add_remove import stage_session
from tests.preflight.expected_media_support import observed, project_with_video


def _payload(path: Path) -> ExportStartCommandPayload:
    """Build the confirmation payload from the live target observation."""
    return ExportStartCommandPayload(observe_local_file(path))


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


def test_qt_admission_adapters_do_not_import_program_evaluation_dtos() -> None:
    root = Path(__file__).parents[2] / "src" / "movix" / "ui" / "qt"
    paths = (root / "_workspace_preview.py", root / "_workspace_export.py")
    imports = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "movix.program":
                imports.append((path.name, tuple(alias.name for alias in node.names)))
    assert imports == []


def test_export_panel_visual_roles_keep_admission_surface_compact() -> None:
    app = _app()
    panel = ExportPanel()
    panel.resize(280, 420)
    panel.show()
    app.processEvents()

    margins = panel.layout().contentsMargins()
    actual_margins = (
        margins.left(),
        margins.top(),
        margins.right(),
        margins.bottom(),
    )
    assert actual_margins == (
        12,
        12,
        12,
        12,
    )
    assert panel.layout().horizontalSpacing() == 8
    assert panel.layout().verticalSpacing() == 8
    for widget, object_name in (
        (panel._preset, "movix-export-preset"),
        (panel._target, "movix-export-target"),
        (panel._browse, "movix-export-browse"),
        (panel._start, "movix-export-start"),
        (panel._cancel, "movix-export-cancel"),
        (panel._retry, "movix-export-retry"),
        (panel._open_output, "movix-export-open-output"),
        (panel._progress, "movix-export-progress"),
        (panel._status, "movix-export-status"),
        (panel._error, "movix-export-error"),
        (panel._recovery, "movix-export-recovery"),
        (panel._publication, "movix-export-publication"),
    ):
        assert widget.objectName() == object_name
    assert panel._error.wordWrap()
    assert panel._recovery.wordWrap()
    assert panel._publication.wordWrap()
    assert panel._job_canvas.wordWrap()
    assert panel._receipt.wordWrap()
    panel.close()


class _PreviewDiagnosticsObserver:
    def __init__(self) -> None:
        self.typed = []
        self.caught = []

    def _observe_preview_admission_failure(self, **fields):
        self.typed.append(fields)
        return True

    def _observe_preview_caught_exception(self, **fields):
        self.caught.append(fields)
        return True


class _ExportDiagnosticsObserver:
    def __init__(self) -> None:
        self.typed = []
        self.caught = []
        self.backend_typed = []
        self.backend_caught = []

    def _observe_export_preflight_or_plan_failure(self, **fields):
        self.typed.append(fields)
        return True

    def _observe_export_caught_exception(self, **fields):
        self.caught.append(fields)
        return True

    def _observe_export_backend_failure(self, **fields):
        self.backend_typed.append(fields)
        return True

    def _observe_export_backend_caught_exception(self, **fields):
        self.backend_caught.append(fields)
        return True


def _preview_runtime(
    tmp_path,
    observer: _PreviewDiagnosticsObserver,
    owner: MediaObservationOwner | None = None,
    project_session=None,
    *,
    project_id: str = "preview-admission-project",
    session_suffix: str = "preview-admission",
    tab_id: str = "tab-preview-admission",
    runtime_id: str = "runtime-preview-admission",
):
    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt._workspace_preview import _WorkspacePreviewRuntime

    if project_session is None:
        project, _asset = project_with_video(
            project_id=project_id,
            expected_baseline=None,
        )
        project, session = stage_session(suffix=session_suffix, project=project)
    else:
        project, session = project_session
    parent = QWidget()
    panel = ReferencePreviewPanel(parent)
    observation_owner = owner or MediaObservationOwner()
    observations = []
    runtime = _WorkspacePreviewRuntime(
        tab_id=tab_id,
        session_id=session.session_id,
        runtime_id=runtime_id,
        runtime_generation=0,
        project=project,
        project_revision=0,
        session=session,
        project_path=(tmp_path / "preview.movix").resolve(),
        panel=panel,
        parent=parent,
        transport_callback=lambda _command_id: None,
        seek_callback=lambda _at: None,
        observation_callback=observations.append,
        observation_owner=observation_owner,
        diagnostics_observer=observer,
    )
    return parent, project, session, runtime, observation_owner, observations


def _runtime(tmp_path, observer=None):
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
        diagnostics_observer=observer,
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
    observer = _ExportDiagnosticsObserver()
    parent, _project, runtime, backend, owner = _runtime(tmp_path, observer)

    _observation, job_id, error = runtime.start_export(
        _payload((tmp_path / "blocked.mp4").resolve())
    )

    assert job_id is None
    assert error is not None
    assert error.phase == "preflight"
    assert error.code == "worker_failed"
    assert preflight_calls == []
    assert backend.requests == ()
    assert runtime.coordinator.state.status is ExportStatus.IDLE
    assert observer.typed
    assert observer.typed[-1]["source"] == "export"
    assert observer.typed[-1]["category"] == "export_preflight_or_plan_failure"
    assert observer.typed[-1]["code"] == "worker_failed"
    assert observer.typed[-1]["phase"] == "delivery"
    assert observer.typed[-1]["job"] is None
    runtime.close()
    owner.close()
    parent.deleteLater()


def test_export_plan_caught_boundary_is_stable_and_before_backend_start(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    import movix.ui.qt._workspace_export as workspace_export

    observer = _ExportDiagnosticsObserver()

    def raise_plan(*_args, **_kwargs):
        raise RuntimeError("export plan raw message")

    monkeypatch.setattr(
        workspace_export,
        "_build_media_observation_batch_plan_with_result",
        raise_plan,
    )
    parent, _project, runtime, backend, owner = _runtime(tmp_path, observer)
    try:
        _observation, job_id, error = runtime.start_export(
            _payload((tmp_path / "blocked.mp4").resolve())
        )
        assert job_id is None
        assert error is not None
        assert error.code == "media_observation_unavailable"
        assert error.phase == "plan"
        assert error.message == "Export admission is unavailable."
        assert "export plan raw message" not in error.message
        assert observer.typed == []
        assert observer.caught
        assert observer.caught[-1]["source"] == "export"
        assert observer.caught[-1]["category"] == "export_preflight_or_plan_failure"
        assert observer.caught[-1]["code"] == "export_plan_exception"
        assert observer.caught[-1]["phase"] == "plan"
        assert observer.caught[-1]["lifecycle"] == "failed"
        assert observer.caught[-1]["late_discarded"] is False
        assert observer.caught[-1]["batch"] is None
        assert observer.caught[-1]["subscription"] is None
        assert observer.caught[-1]["job"] is None
        assert backend.requests == ()
        assert runtime.coordinator.state.status is ExportStatus.IDLE
        assert runtime._last_admission_correlation is None
    finally:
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
    diagnostics_calls = []

    class _DiagnosticsObserver:
        def _observe_preview_admission_failure(self, **fields):
            diagnostics_calls.append(fields)
            return True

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
        diagnostics_observer=_DiagnosticsObserver(),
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
    assert diagnostics_calls
    assert diagnostics_calls[-1]["category"] == "preview_admission_failure"
    assert diagnostics_calls[-1]["code"] == "worker_failed"
    assert diagnostics_calls[-1]["phase"] == "delivery"
    assert diagnostics_calls[-1]["batch"] not in {None, "-"}
    assert isinstance(diagnostics_calls[-1]["batch_revision"], int)
    assert diagnostics_calls[-1]["subscription"] not in {None, "-"}
    assert "probe failed" not in runtime._state.error.message
    runtime.close()
    owner.close()
    parent.deleteLater()


def test_preview_plan_and_subscribe_caught_boundaries_are_failed_not_late(
    tmp_path,
    monkeypatch,
) -> None:
    import movix.ui.qt._workspace_preview as workspace_preview

    observer = _PreviewDiagnosticsObserver()

    def raise_plan(*_args, **_kwargs):
        raise RuntimeError("plan raw message")

    original_planner = workspace_preview._build_media_observation_batch_plan_with_result
    monkeypatch.setattr(
        workspace_preview,
        "_build_media_observation_batch_plan_with_result",
        raise_plan,
    )
    parent, _project, _session, runtime, owner, _observations = _preview_runtime(
        tmp_path,
        observer,
    )
    try:
        assert observer.caught[-1]["code"] == "preview_plan_exception"
        assert observer.caught[-1]["phase"] == "plan"
        assert observer.caught[-1]["lifecycle"] == "failed"
        assert observer.caught[-1]["late_discarded"] is False
        assert observer.typed == []
        assert runtime.coordinator is None
        assert runtime._video_decoder is None
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()

    observer = _PreviewDiagnosticsObserver()
    owner = MediaObservationOwner()
    monkeypatch.setattr(
        workspace_preview,
        "_build_media_observation_batch_plan_with_result",
        original_planner,
    )

    def raise_subscribe(*_args, **_kwargs):
        raise RuntimeError("subscribe raw message")

    monkeypatch.setattr(owner, "subscribe_batch", raise_subscribe)
    parent, _project, _session, runtime, owner, _observations = _preview_runtime(
        tmp_path,
        observer,
        owner,
    )
    try:
        assert observer.caught[-1]["code"] == "preview_subscribe_exception"
        assert observer.caught[-1]["phase"] == "subscribe"
        assert observer.caught[-1]["lifecycle"] == "failed"
        assert observer.caught[-1]["late_discarded"] is False
        assert observer.typed == []
        assert runtime.coordinator is None
        assert runtime._video_decoder is None
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_delivery_caught_boundary_is_failed_and_does_not_enter_preflight(
    tmp_path,
    monkeypatch,
) -> None:
    import movix.ui.qt._workspace_preview as workspace_preview

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("worker raw message")
        ),
    )
    monkeypatch.setattr(
        workspace_preview,
        "_failure_reason_code",
        lambda _failure: (_ for _ in ()).throw(RuntimeError("delivery raw message")),
    )
    observer = _PreviewDiagnosticsObserver()
    parent, _project, _session, runtime, owner, observations = _preview_runtime(
        tmp_path,
        observer,
    )
    try:
        _wait_until(lambda: bool(observer.caught))
        assert observer.caught[-1]["code"] == "preview_delivery_exception"
        assert observer.caught[-1]["phase"] == "delivery"
        assert observer.caught[-1]["lifecycle"] == "failed"
        assert observer.caught[-1]["late_discarded"] is False
        assert observer.caught[-1]["batch"] not in {None, "-"}
        assert isinstance(observer.caught[-1]["batch_revision"], int)
        assert observer.caught[-1]["subscription"] not in {None, "-"}
        assert observer.typed == []
        assert runtime.coordinator is None
        assert runtime._video_decoder is None
        assert runtime._state.error is not None
        assert runtime._state.error.code == "preview_admission_unavailable"
        assert len(observations) == 1
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_delivery_typed_result_failure_stays_typed_before_preflight(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        lambda _work_name, _target, *, location, **_kwargs: AssetUnavailableMedia(
            "asset-1",
            location,
            MediaObservationOutcome.MISSING,
            MediaObservationReason.MEDIA_FILE_MISSING,
        ),
    )
    observer = _PreviewDiagnosticsObserver()
    parent, _project, _session, runtime, owner, _observations = _preview_runtime(
        tmp_path,
        observer,
    )
    try:
        _wait_until(lambda: bool(observer.typed))
        assert observer.typed[0]["phase"] == "delivery"
        assert observer.typed[0]["code"] == "media_file_missing"
        assert observer.typed[0]["lifecycle"] == "failed"
        assert observer.typed[0]["late_discarded"] is False
        assert any(
            fields["phase"] == "preflight" and fields["code"] == "media_missing"
            for fields in observer.typed
        )
        assert runtime.coordinator is None
        assert runtime._video_decoder is None
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_preflight_caught_boundary_is_failed_before_stack_creation(
    tmp_path,
    monkeypatch,
) -> None:
    import movix.ui.qt._workspace_preview as workspace_preview
    from tests.preflight.expected_media_support import observed

    project, _asset = project_with_video(
        project_id="preview-preflight-exception-project",
        expected_baseline=None,
    )
    project, session = stage_session(
        suffix="preview-preflight-exception",
        project=project,
    )

    def observe_ready(_work_name, _target, *, location, **_kwargs):
        return observed(project.get_asset("asset-1"))

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)
    monkeypatch.setattr(
        workspace_preview,
        "evaluate_preview_program_preflight",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("preflight raw message")
        ),
    )
    observer = _PreviewDiagnosticsObserver()
    parent, _project, _session, runtime, owner, observations = _preview_runtime(
        tmp_path,
        observer,
        project_session=(project, session),
    )
    try:
        _wait_until(lambda: bool(observer.caught))
        fields = observer.caught[-1]
        assert fields["code"] == "preview_preflight_exception"
        assert fields["phase"] == "preflight"
        assert fields["lifecycle"] == "failed"
        assert fields["late_discarded"] is False
        assert observer.typed == []
        assert runtime.coordinator is None
        assert runtime._video_decoder is None
        assert len(observations) == 1
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_terminal_late_delivery_is_debug_only_and_frozen(
    tmp_path,
    monkeypatch,
) -> None:
    import movix.ui.qt._workspace_preview as workspace_preview

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("worker")),
    )
    observer = _PreviewDiagnosticsObserver()
    parent, _project, _session, runtime, owner, observations = _preview_runtime(
        tmp_path,
        observer,
    )
    blocked_calls = []
    monkeypatch.setattr(
        runtime,
        "_set_blocked",
        lambda *args: blocked_calls.append(args),
    )

    def close_then_raise(_failure):
        runtime.close()
        raise RuntimeError("late delivery raw message")

    monkeypatch.setattr(workspace_preview, "_failure_reason_code", close_then_raise)
    try:
        _wait_until(lambda: bool(observer.caught))
        fields = observer.caught[-1]
        assert fields["code"] == "preview_delivery_exception"
        assert fields["phase"] == "delivery"
        assert fields["lifecycle"] == "terminal"
        assert fields["late_discarded"] is True
        assert fields["batch"] not in {None, "-"}
        assert fields["subscription"] not in {None, "-"}
        assert observer.typed == []
        assert blocked_calls == []
        assert runtime.coordinator is None
        assert runtime._video_decoder is None
        assert runtime.is_closed
        assert len(observations) == 0
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_terminal_late_preflight_is_debug_only_and_does_not_rebuild(
    tmp_path,
    monkeypatch,
) -> None:
    import movix.ui.qt._workspace_preview as workspace_preview
    from tests.preflight.expected_media_support import observed

    project, _asset = project_with_video(
        project_id="preview-terminal-preflight-project",
        expected_baseline=None,
    )
    project, session = stage_session(
        suffix="preview-terminal-preflight",
        project=project,
    )
    evaluation_ready = threading.Event()

    def observe_ready(_work_name, _target, *, location, **_kwargs):
        assert evaluation_ready.wait(timeout=3)
        return observed(project.get_asset("asset-1"))

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)
    observer = _PreviewDiagnosticsObserver()
    parent, _project, _session, runtime, owner, observations = _preview_runtime(
        tmp_path,
        observer,
        project_session=(project, session),
    )
    blocked_calls = []
    monkeypatch.setattr(
        runtime,
        "_set_blocked",
        lambda *args: blocked_calls.append(args),
    )

    def close_then_raise(*_args, **_kwargs):
        runtime.close()
        raise RuntimeError("late preflight raw message")

    monkeypatch.setattr(
        workspace_preview,
        "evaluate_preview_program_preflight",
        close_then_raise,
    )
    evaluation_ready.set()
    try:
        _wait_until(lambda: bool(observer.caught))
        fields = observer.caught[-1]
        assert fields["code"] == "preview_preflight_exception"
        assert fields["phase"] == "preflight"
        assert fields["lifecycle"] == "terminal"
        assert fields["late_discarded"] is True
        assert observer.typed == []
        assert blocked_calls == []
        assert runtime.coordinator is None
        assert runtime._video_decoder is None
        assert runtime.is_closed
        assert len(observations) == 0
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_refresh_keeps_retired_caught_correlation_frozen(
    tmp_path,
    monkeypatch,
) -> None:
    import movix.ui.qt._workspace_preview as workspace_preview

    project, _asset = project_with_video(
        project_id="preview-refresh-correlation-project",
        expected_baseline=None,
    )
    project, session = stage_session(
        suffix="preview-refresh-correlation",
        project=project,
    )
    refreshed_project, _asset = project_with_video(
        project_id=project.id,
        expected_baseline=None,
    )
    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("refresh worker raw message")
        ),
    )
    deliveries = []
    original_observed_batch = workspace_preview._WorkspacePreviewRuntime._observed_batch

    def capture_delivery(self, delivery):
        deliveries.append(delivery)
        return original_observed_batch(self, delivery)

    monkeypatch.setattr(
        workspace_preview._WorkspacePreviewRuntime,
        "_observed_batch",
        capture_delivery,
    )
    original_failure_reason_code = workspace_preview._failure_reason_code
    refreshed = False
    observer = _PreviewDiagnosticsObserver()
    owner = MediaObservationOwner()
    parent, _project, _session, runtime, owner, _observations = _preview_runtime(
        tmp_path,
        observer,
        owner,
        project_session=(project, session),
    )

    def refresh_then_raise(failure):
        nonlocal refreshed
        if not refreshed:
            refreshed = True
            runtime.refresh_project(
                refreshed_project,
                (tmp_path / "refreshed.movix").resolve(),
                project_revision=7,
            )
            raise RuntimeError("retired delivery raw message")
        return original_failure_reason_code(failure)

    monkeypatch.setattr(
        workspace_preview,
        "_failure_reason_code",
        refresh_then_raise,
    )
    try:
        _wait_until(
            lambda: any(fields["late_discarded"] for fields in observer.caught)
        )
        late = next(fields for fields in observer.caught if fields["late_discarded"])
        assert late["code"] == "preview_delivery_exception"
        assert late["lifecycle"] == "terminal"
        assert late["project_id"] == project.id
        assert late["project_revision"] == 0
        assert late["request_revision"] == 1
        assert late["request_id"] != runtime._request_id
        assert runtime._project_revision == 7
        assert runtime._request_revision == 2

        _wait_until(
            lambda: len(deliveries) >= 2
            and runtime._batch_subscription is None
            and runtime._active_admission is None
        )
        old_delivery = next(
            delivery
            for delivery in deliveries
            if delivery.subscription_id == late["subscription"]
        )
        new_delivery = next(
            delivery
            for delivery in deliveries
            if delivery.subscription_id != late["subscription"]
        )
        retired = runtime._retired_admission
        assert retired is not None
        assert retired[0] == new_delivery.subscription_id

        caught_count = len(observer.caught)
        runtime._observed_batch(old_delivery)
        runtime._observed_batch(
            replace(old_delivery, subscription_id="unknown-preview-subscription")
        )
        runtime._observed_batch(new_delivery)
        assert len(observer.caught) == caught_count
        assert runtime._retired_admission == retired
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_retired_admission_window_is_bounded_replaced_and_cleared(
    tmp_path,
) -> None:
    observer = _PreviewDiagnosticsObserver()
    parent, project, _session, runtime, owner, _observations = _preview_runtime(
        tmp_path,
        observer,
    )
    try:
        first_subscription = runtime._batch_subscription
        assert first_subscription is not None

        runtime.refresh_project(
            project,
            (tmp_path / "preview-refresh-one.movix").resolve(),
            project_revision=1,
        )
        first_retired = runtime._retired_admission
        assert first_retired is not None
        assert first_retired[0] == first_subscription.subscription_id

        second_subscription = runtime._batch_subscription
        assert second_subscription is not None
        runtime.refresh_project(
            project,
            (tmp_path / "preview-refresh-two.movix").resolve(),
            project_revision=2,
        )
        second_retired = runtime._retired_admission
        assert second_retired is not None
        assert second_retired[0] == second_subscription.subscription_id
        assert second_retired[1] is not first_retired[1]

        runtime.close()
        assert runtime._retired_admission is None
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_refresh_same_revision_is_idempotent(tmp_path) -> None:
    observer = _PreviewDiagnosticsObserver()
    parent, project, _session, runtime, owner, _observations = _preview_runtime(
        tmp_path,
        observer,
    )
    try:
        subscription = runtime._batch_subscription
        request_revision = runtime._request_revision
        project_path = (tmp_path / "preview.movix").resolve()

        runtime.refresh_project(
            project,
            project_path,
            project_revision=0,
        )

        assert runtime._batch_subscription is subscription
        assert runtime._request_revision == request_revision
        assert runtime._project_revision == 0
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_preview_two_tabs_keep_distinct_caught_correlations(
    tmp_path,
    monkeypatch,
) -> None:
    import movix.ui.qt._workspace_preview as workspace_preview

    project_a, _asset = project_with_video(
        project_id="preview-tab-a-project",
        expected_baseline=None,
    )
    project_a, session_a = stage_session(
        suffix="preview-tab-a",
        project=project_a,
    )
    project_b, _asset = project_with_video(
        project_id="preview-tab-b-project",
        expected_baseline=None,
    )
    project_b, session_b = stage_session(
        suffix="preview-tab-b",
        project=project_b,
    )
    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("two-tab worker raw message")
        ),
    )
    monkeypatch.setattr(
        workspace_preview,
        "_failure_reason_code",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("two-tab delivery raw message")
        ),
    )
    observer = _PreviewDiagnosticsObserver()
    owner = MediaObservationOwner()
    parent_a, _project, _session, runtime_a, owner, _observations_a = _preview_runtime(
        tmp_path,
        observer,
        owner,
        project_session=(project_a, session_a),
        tab_id="tab-preview-a",
        runtime_id="runtime-preview-a",
    )
    parent_b, _project, _session, runtime_b, _owner, _observations_b = _preview_runtime(
        tmp_path,
        observer,
        owner,
        project_session=(project_b, session_b),
        tab_id="tab-preview-b",
        runtime_id="runtime-preview-b",
    )
    try:
        _wait_until(lambda: len(observer.caught) >= 2)
        by_tab = {fields["tab_id"]: fields for fields in observer.caught}
        assert set(by_tab) == {"tab-preview-a", "tab-preview-b"}
        assert by_tab["tab-preview-a"]["runtime_id"] == "runtime-preview-a"
        assert by_tab["tab-preview-a"]["project_id"] == project_a.id
        assert by_tab["tab-preview-b"]["runtime_id"] == "runtime-preview-b"
        assert by_tab["tab-preview-b"]["project_id"] == project_b.id
        assert all(fields["lifecycle"] == "failed" for fields in by_tab.values())
        assert all(not fields["late_discarded"] for fields in by_tab.values())
        assert by_tab["tab-preview-a"]["request_id"] != by_tab["tab-preview-b"]["request_id"]
    finally:
        if not runtime_a.is_closed:
            runtime_a.close()
        if not runtime_b.is_closed:
            runtime_b.close()
        owner.close()
        parent_a.deleteLater()
        parent_b.deleteLater()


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
        _payload(target)
    )

    assert error is None
    assert job_id is not None
    assert len(backend.requests) == 1
    assert target.read_bytes() == b"existing"
    backend.complete(job_id)
    _wait_until(lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED)
    runtime.pump()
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
        _payload(target)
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


def test_backend_typed_failure_uses_bound_lease_and_stable_ui_message(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    import movix.ui.qt._workspace_export as workspace_export

    project_holder = {}

    def observe_ready(asset_id, _target, *, location, **_kwargs):
        return observed(project_holder["asset"])

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)
    observer = _ExportDiagnosticsObserver()
    parent, project, runtime, backend, owner = _runtime(tmp_path, observer)
    project_holder["asset"] = project.get_asset("asset-1")

    try:
        target = (tmp_path / "backend-typed.mp4").resolve()
        _observation, job_id, error = runtime.start_export(
            _payload(target)
        )
        assert error is None
        assert job_id is not None
        runtime.commit_export_launch("lease-typed", job_id)
        backend.fail(
            job_id,
            ExportBackendError(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "RAW_PROVIDER_MESSAGE",
                ExportPhase.PREFLIGHT,
                path="C:/private/provider.mp4",
                diagnostics=("RAW_PROVIDER_DIAGNOSTICS",),
            ),
        )

        _wait_until(
            lambda: bool(observer.backend_typed) and runtime._lease_id is None
        )
        fields = observer.backend_typed[-1]
        assert observer.backend_caught == []
        assert fields["category"] == "export_backend_failure"
        assert fields["code"] == "media_offline"
        assert fields["phase"] == "preflight"
        assert fields["lifecycle"] == "failed"
        assert fields["job"] == job_id
        assert fields["lease"] == "lease-typed"
        assert fields["late_discarded"] is False

        state = runtime.coordinator.state
        assert state.error is not None
        ui_error = workspace_export._state_error(state, "poll")
        assert ui_error.message == "Export source media is unavailable."
        assert ui_error.details == ()
        assert "RAW_PROVIDER" not in ui_error.message
        assert runtime.panel.export_state is not None
        assert runtime.panel.export_state.error is not None
        assert runtime.panel.export_state.error.message == ui_error.message
        assert runtime.panel.export_state.error.details == ()
        assert runtime.panel.export_state.error.diagnostics == ()
        from movix.ui.qt.product_shell import _product_owner_error_text

        assert _product_owner_error_text(ui_error) == ui_error.message
        assert runtime._lease_id is None
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_backend_unknown_exception_is_caught_once_and_kept_out_of_ui(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    import movix.ui.qt._workspace_export as workspace_export

    project_holder = {}

    def observe_ready(asset_id, _target, *, location, **_kwargs):
        return observed(project_holder["asset"])

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)
    observer = _ExportDiagnosticsObserver()
    parent, project, runtime, backend, owner = _runtime(tmp_path, observer)
    project_holder["asset"] = project.get_asset("asset-1")

    def raise_backend(_request, callbacks):
        callbacks.phase_changed(ExportPhase.RENDER)
        raise RuntimeError("RAW_BACKEND_PROVIDER_MESSAGE")

    monkeypatch.setattr(backend, "run", raise_backend)
    try:
        target = (tmp_path / "backend-unknown.mp4").resolve()
        _observation, job_id, error = runtime.start_export(
            _payload(target)
        )
        assert error is None
        assert job_id is not None
        runtime.commit_export_launch("lease-unknown", job_id)
        terminal = runtime.coordinator.wait_for_terminal(timeout=2)
        assert terminal.status is ExportStatus.ERROR
        _wait_until(lambda: bool(observer.backend_caught))
        runtime.pump()
        assert runtime._lease_id is None

        fields = observer.backend_caught[-1]
        assert observer.backend_typed == []
        assert fields["category"] == "export_backend_failure"
        assert fields["code"] == "export_backend_exception"
        assert fields["phase"] == "render"
        assert fields["lifecycle"] == "failed"
        assert fields["job"] == job_id
        assert fields["lease"] == "lease-unknown"
        assert fields["late_discarded"] is False
        assert isinstance(fields["exception"], RuntimeError)

        state = runtime.coordinator.state
        assert state.error is not None
        assert state.error.code == "export_backend_unexpected"
        assert state.error.diagnostics == ()
        ui_error = workspace_export._state_error(state, "poll")
        assert ui_error.message == "Export backend failed unexpectedly."
        assert ui_error.details == ()
        assert "RAW_BACKEND" not in ui_error.message
        assert runtime.panel.export_state is not None
        assert runtime.panel.export_state.error is not None
        assert runtime.panel.export_state.error.message == ui_error.message
        assert runtime.panel.export_state.error.details == ()
        assert runtime.panel.export_state.error.diagnostics == ()
        from movix.ui.qt.product_shell import _product_owner_error_text

        assert _product_owner_error_text(ui_error) == ui_error.message
        assert runtime._lease_id is None
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_backend_diagnostic_retention_is_bounded_across_terminal_rounds(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    project_holder = {}

    def observe_ready(asset_id, _target, *, location, **_kwargs):
        return observed(project_holder["asset"])

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)
    observer = _ExportDiagnosticsObserver()
    parent, project, runtime, backend, owner = _runtime(tmp_path, observer)
    project_holder["asset"] = project.get_asset("asset-1")

    def start(target_name: str) -> str:
        _observation, job_id, error = runtime.start_export(
            _payload((tmp_path / target_name).resolve())
        )
        assert error is None
        assert job_id is not None
        assert len(runtime._backend_correlations) == 1
        assert len(runtime._pending_backend_diagnostics) == 0
        runtime.commit_export_launch(f"lease-{job_id}", job_id)
        backend.wait_until_running()
        return job_id

    try:
        completed_job = start("bounded-completed.mp4")
        backend.complete(completed_job)
        _wait_until(lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED)
        runtime.pump()
        assert runtime._backend_correlations == {}
        assert runtime._pending_backend_diagnostics == {}

        failed_job = start("bounded-failed.mp4")
        backend.fail(
            failed_job,
            ExportBackendError(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "RAW_PROVIDER_MESSAGE",
                ExportPhase.PREFLIGHT,
            ),
        )
        _wait_until(
            lambda: bool(observer.backend_typed)
            and runtime.coordinator.state.status is ExportStatus.ERROR
        )
        runtime.pump()
        assert set(runtime._backend_correlations) == {failed_job}
        assert len(runtime._backend_correlations) == 1
        assert len(runtime._pending_backend_diagnostics) == 0

        _observation, retried_job, error = runtime.retry_export(None)
        assert error is None
        assert retried_job is not None
        assert retried_job != failed_job
        assert set(runtime._backend_correlations) == {retried_job}
        assert len(runtime._pending_backend_diagnostics) == 0
        runtime.commit_export_launch(f"lease-{retried_job}", retried_job)
        backend.wait_until_running()
        backend.complete(retried_job)
        _wait_until(lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED)
        runtime.pump()
        assert runtime._backend_correlations == {}
        assert runtime._pending_backend_diagnostics == {}

        cancelled_job = start("bounded-cancelled.mp4")
        runtime.cancel_export()
        _wait_until(lambda: runtime.coordinator.state.status is ExportStatus.CANCELLED)
        runtime.pump()
        assert cancelled_job == runtime.coordinator.state.job_id
        assert runtime._backend_correlations == {}
        assert runtime._pending_backend_diagnostics == {}
        runtime.close()
        assert runtime._backend_correlations == {}
        assert runtime._pending_backend_diagnostics == {}
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_backend_pending_and_terminal_late_diagnostics_are_single_use(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    project_holder = {}

    def observe_ready(asset_id, _target, *, location, **_kwargs):
        return observed(project_holder["asset"])

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)
    observer = _ExportDiagnosticsObserver()
    parent, project, runtime, backend, owner = _runtime(tmp_path, observer)
    project_holder["asset"] = project.get_asset("asset-1")

    try:
        _observation, job_id, error = runtime.start_export(
            _payload((tmp_path / "pending-current.mp4").resolve())
        )
        assert error is None
        assert job_id is not None
        request = runtime.coordinator.last_request
        assert request is not None
        entry = runtime._backend_correlations.pop(job_id)
        assert entry[1] is None

        typed_error = ExportBackendError(
            ExportBackendErrorCode.MEDIA_CHANGED,
            "RAW_PROVIDER_MESSAGE",
            ExportPhase.PREFLIGHT,
        )
        runtime._receive_backend_diagnostics(
            request=request,
            job_id=job_id,
            error=typed_error,
            exception=None,
            phase=ExportPhase.PREFLIGHT,
            late_discarded=False,
        )
        assert set(runtime._pending_backend_diagnostics) == {job_id}

        unknown_request = SimpleNamespace(job_id="unknown-job")
        runtime._receive_backend_diagnostics(
            request=unknown_request,
            job_id="unknown-job",
            error=typed_error,
            exception=None,
            phase=ExportPhase.PREFLIGHT,
            late_discarded=False,
        )
        assert set(runtime._pending_backend_diagnostics) == {job_id}

        runtime._backend_correlations[job_id] = entry
        runtime.commit_export_launch("lease-pending", job_id)
        assert len(observer.backend_typed) == 1
        assert runtime._pending_backend_diagnostics == {}
        assert set(runtime._backend_correlations) == {job_id}

        runtime._receive_backend_diagnostics(
            request=request,
            job_id=job_id,
            error=None,
            exception=RuntimeError("RAW_LATE_PROVIDER_MESSAGE"),
            phase=ExportPhase.RENDER,
            late_discarded=True,
        )
        assert len(observer.backend_caught) == 1
        assert observer.backend_caught[0]["late_discarded"] is True
        assert runtime._backend_correlations == {}
        assert runtime._pending_backend_diagnostics == {}

        runtime._receive_backend_diagnostics(
            request=request,
            job_id=job_id,
            error=None,
            exception=RuntimeError("RETIRED_LATE_PROVIDER_MESSAGE"),
            phase=ExportPhase.RENDER,
            late_discarded=True,
        )
        runtime._receive_backend_diagnostics(
            request=unknown_request,
            job_id="unknown-job",
            error=None,
            exception=RuntimeError("UNKNOWN_LATE_PROVIDER_MESSAGE"),
            phase=ExportPhase.RENDER,
            late_discarded=True,
        )
        assert len(observer.backend_caught) == 1
        assert runtime._backend_correlations == {}
        assert runtime._pending_backend_diagnostics == {}

        backend.complete(job_id)
        _wait_until(lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED)
        runtime.pump()
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def _ready_media(monkeypatch, project) -> None:
    asset = project.get_asset("asset-1")

    def observe_ready(*_args, **_kwargs):
        return observed(asset)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe_ready)


def test_start_refuses_confirmed_target_that_disappeared(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    target = (tmp_path / "vanished.mp4").resolve()
    target.write_bytes(b"confirmed-output")
    observation = observe_local_file(target)
    assert observation.existed
    target.unlink()
    try:
        _observation, job_id, error = runtime.start_export(
            ExportStartCommandPayload(observation)
        )

        assert job_id is None
        assert error is not None
        assert error.code == "export_target_stale"
        assert error.details == (("reason", "missing"),)
        assert backend.requests == ()
        assert runtime.coordinator.state.status is ExportStatus.IDLE
        assert not target.exists()
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_start_accepts_unchanged_confirmed_existing_target(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    target = (tmp_path / "existing-confirmed.mp4").resolve()
    target.write_bytes(b"confirmed-output")
    observation = observe_local_file(target)
    try:
        _observation, job_id, error = runtime.start_export(
            ExportStartCommandPayload(observation)
        )

        assert job_id is not None
        assert error is None
        assert len(backend.requests) == 1
        assert runtime.coordinator.state.status is ExportStatus.RUNNING
        assert target.read_bytes() == b"confirmed-output"
        backend.complete(job_id)
        _wait_until(
            lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED
        )
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_start_refuses_confirmed_target_replaced_after_confirmation(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    target = (tmp_path / "replaced-after-confirm.mp4").resolve()
    target.write_bytes(b"object-a")
    observation = observe_local_file(target)
    target.write_bytes(b"object-b-external")
    try:
        _observation, job_id, error = runtime.start_export(
            ExportStartCommandPayload(observation)
        )

        assert job_id is None
        assert error is not None
        assert error.code == "export_target_stale"
        assert error.details[0][0] == "reason"
        assert backend.requests == ()
        assert target.read_bytes() == b"object-b-external"
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def _failed_export_target(tmp_path, monkeypatch, backend, runtime):
    target = (tmp_path / "retry-target.mp4").resolve()
    _observation, job_id, error = runtime.start_export(_payload(target))
    assert error is None
    assert job_id is not None
    runtime.commit_export_launch(f"lease-{job_id}", job_id)
    backend.wait_until_running()
    backend.fail(
        job_id,
        ExportBackendError(
            ExportBackendErrorCode.MEDIA_OFFLINE,
            "source offline",
            ExportPhase.PREFLIGHT,
        ),
    )
    _wait_until(lambda: runtime.coordinator.state.status is ExportStatus.ERROR)
    runtime.pump()
    return target, job_id


def test_retry_reuses_neither_stale_authorization_nor_observation(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    try:
        target, first_job = _failed_export_target(
            tmp_path,
            monkeypatch,
            backend,
            runtime,
        )
        target.write_bytes(b"object-b")
        confirmed_b = observe_local_file(target)
        target.write_bytes(b"object-c-external")

        _o, refused_job, refused_error = runtime.retry_export(
            ExportStartCommandPayload(confirmed_b)
        )

        assert refused_job is None
        assert refused_error is not None
        assert refused_error.code == "export_target_stale"
        assert runtime.coordinator.last_request is not None
        assert runtime.coordinator.last_request.job_id == first_job
        assert target.read_bytes() == b"object-c-external"
        assert len(backend.requests) == 1
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_retry_unchanged_existing_target_creates_new_confirmed_job(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    try:
        target, first_job = _failed_export_target(
            tmp_path,
            monkeypatch,
            backend,
            runtime,
        )
        target.write_bytes(b"object-b")

        _o, retried_job, error = runtime.retry_export(_payload(target))

        assert retried_job is not None
        assert retried_job != first_job
        assert error is None
        assert runtime.coordinator.last_request.job_id == retried_job
        assert target.read_bytes() == b"object-b"
        assert len(backend.requests) == 2
        backend.complete(retried_job)
        _wait_until(
            lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED
        )
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_retry_missing_target_forms_new_job_from_fresh_observation(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    try:
        target, first_job = _failed_export_target(
            tmp_path,
            monkeypatch,
            backend,
            runtime,
        )

        _o, retried_job, retried_error = runtime.retry_export(_payload(target))

        assert retried_error is None
        assert retried_job is not None
        assert retried_job != first_job
        retried_request = runtime.coordinator.last_request
        assert retried_request is not None
        assert not retried_request.target_observation.existed
        backend.wait_until_running()
        backend.complete(retried_job)
        _wait_until(lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED)
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def _cleanup_warning_report(target: Path) -> ExportPublicationReport:
    sibling = target.parent / "residual.sibling.mp4"
    return ExportPublicationReport(
        target_path=str(target),
        target_preserved=True,
        temporary_cleaned=False,
        unpublished_output_path=str(target.parent / ".target.tmp.mp4"),
        artifacts=(
            ExportArtifact(
                ExportArtifactKind.TEMPORARY_OUTPUT,
                str(target.parent / ".target.tmp.mp4"),
                cleaned=False,
                cleanup_code=(
                    ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED
                ),
            ),
            ExportArtifact(
                ExportArtifactKind.PUBLICATION_SIBLING,
                str(sibling),
                cleaned=False,
                cleanup_code=(
                    ExportCleanupCode.PUBLICATION_SIBLING_CLEANUP_FAILED
                ),
            ),
        ),
    )


def test_export_panel_shows_success_receipt_cleanup_warning(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    import movix.export.fakes as fakes

    original_receipt = fakes._receipt

    def warning_receipt(request):
        target = Path(request.target_path)
        return replace(
            original_receipt(request),
            publication=_cleanup_warning_report(target),
        )

    monkeypatch.setattr(fakes, "_receipt", warning_receipt)
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    target = (tmp_path / "warning-success.mp4").resolve()
    try:
        _observation, job_id, error = runtime.start_export(_payload(target))
        assert error is None
        assert job_id is not None
        backend.wait_until_running()
        backend.complete(job_id)
        _wait_until(
            lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED
        )
        runtime.pump()
        panel = runtime.panel
        assert (
            panel.status_text == "Export completed and the MP4 was verified"
        )
        assert runtime.observe_export().output_path == str(target)
        text = panel.publication_text
        assert (
            "Export completed, but a temporary artifact could not be removed."
            in text
        )
        assert str(target.parent / "residual.sibling.mp4") in text
        assert str(target.parent / ".target.tmp.mp4") in text
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_export_panel_shows_failure_publication_state_and_paths(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    target = (tmp_path / "failure-report.mp4").resolve()
    try:
        _observation, job_id, error = runtime.start_export(_payload(target))
        assert error is None
        assert job_id is not None
        runtime.commit_export_launch(f"lease-{job_id}", job_id)
        backend.wait_until_running()
        backend.fail(
            job_id,
            ExportBackendError(
                ExportBackendErrorCode.TARGET_STALE,
                "RAW PROVIDER MESSAGE",
                ExportPhase.PUBLISH,
                path=str(target),
                publication=_cleanup_warning_report(target),
            ),
        )
        _wait_until(
            lambda: runtime.coordinator.state.status is ExportStatus.ERROR
        )
        runtime.pump()
        panel = runtime.panel
        assert panel.status_text == "Export failed; no target was published"
        text = panel.publication_text
        assert "The existing target was left unchanged." in text
        assert "A temporary artifact remains." in text
        assert str(target.parent / "residual.sibling.mp4") in text
        assert "RAW PROVIDER MESSAGE" not in text
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_runtime_start_with_unobservable_payload_is_structured_and_clean(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    target = (tmp_path / "unobservable.mp4").resolve()
    try:
        _obs, job_id, error = runtime.start_export(
            ExportStartCommandPayload(unobservable_path=target)
        )
        assert job_id is None
        assert error is not None
        assert error.code == "export_target_unobservable"
        assert error.details == (("path", str(target)),)
        assert backend.requests == ()
        assert runtime.coordinator.state.status is ExportStatus.IDLE
        assert runtime._lease_id is None
        assert not target.exists()
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def test_runtime_retry_with_unobservable_payload_is_structured_and_clean(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, project, runtime, backend, owner = _runtime(tmp_path)
    _ready_media(monkeypatch, project)
    target = (tmp_path / "retry-unobservable.mp4").resolve()
    try:
        target, first_job = _failed_export_target(
            tmp_path,
            monkeypatch,
            backend,
            runtime,
        )
        _obs, job_id, error = runtime.retry_export(
            ExportStartCommandPayload(unobservable_path=target)
        )
        assert job_id is None
        assert error is not None
        assert error.code == "export_target_unobservable"
        assert error.details == (("path", str(target)),)
        assert len(backend.requests) == 1
        assert runtime.coordinator.last_request is not None
        assert runtime.coordinator.last_request.job_id == first_job
    finally:
        if not runtime.is_closed:
            runtime.close()
        owner.close()
        parent.deleteLater()


def _quick_baseline() -> ExpectedMediaBaseline:
    """The persisted quick facts of a provisional Asset (no proven cadence)."""

    return ExpectedMediaBaseline(
        "lightweight_file_stream.v0.1",
        "inode:1",
        10,
        20,
        (
            PhysicalStreamSignature(
                0,
                11,
                StreamKind.VIDEO,
                Fraction(1, 90_000),
                Time.zero(),
                Time.zero(),
                Time.seconds(1),
                VideoFrameRateMode.UNKNOWN,
                None,
                VideoDisplayTransform(),
                1_920,
                1_080,
                Fraction(1, 1),
                None,
            ),
        ),
    )


def _provisional_project(
    *,
    validation: MediaValidationRecord | None = None,
) -> Project:
    project = Project.create(
        name="Provisional export",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="export-provisional-project",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target(
            str(Path.cwd() / "media" / "provisional.mov")
        ),
        expected_media_baseline=_quick_baseline(),
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(1),
                frame_rate=None,
                frame_rate_mode=VideoFrameRateMode.UNKNOWN,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        validation=(
            MediaValidationRecord.pending(FrameRate(25))
            if validation is None
            else validation
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    element = VideoElement(
        "video-clip-1-element",
        asset.id,
        asset.streams[0].id,
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.zero(), Time.seconds(1)),
    )
    editor.insert_clip(
        track.id,
        Clip(
            "video-clip-1",
            "video-clip-1",
            TimeRange(Time.zero(), Time.seconds(1)),
            (element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(),
        ),
    )
    return project


def _provisional_runtime(tmp_path, monkeypatch, project=None):
    """Build the export runtime for a provisional Asset.

    Every observation request is recorded. The quick index is answered from the
    persisted quick facts; a whole-file ``FULL_SCAN`` request fails the test
    instead of silently waiting for the background verification.
    """

    parent = QWidget()
    project = _provisional_project() if project is None else project
    _project, session = stage_session(
        suffix="export-provisional",
        project=project,
    )
    backend = FakeExportBackend(auto_complete=False)
    owner = MediaObservationOwner()
    panel = ExportPanel(parent)
    runtime = _WorkspaceExportRuntime(
        tab_id="tab-export-provisional",
        session_id="session-export-provisional",
        runtime_id="runtime-export-provisional",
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
        diagnostics_observer=None,
        backend=backend,
    )
    modes: list[CadenceProbeMode] = []

    def observe(*_args, cadence_probe_mode=CadenceProbeMode.FULL_SCAN, **_kwargs):
        modes.append(cadence_probe_mode)
        assert cadence_probe_mode is not CadenceProbeMode.FULL_SCAN, (
            "Export must not request a whole-file cadence scan"
        )
        asset = project.get_asset("asset-1")
        return observed(asset, signature=_quick_baseline())

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    return parent, project, runtime, backend, owner, modes


def test_provisional_media_exports_without_requesting_a_full_scan(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, _project, runtime, backend, owner, modes = _provisional_runtime(
        tmp_path,
        monkeypatch,
    )
    target = (tmp_path / "provisional.mp4").resolve()

    try:
        _observation, job_id, error = runtime.start_export(_payload(target))

        assert error is None
        assert job_id is not None
        assert modes == [CadenceProbeMode.NONE]
        assert len(backend.requests) == 1
        backend.complete(job_id)
        _wait_until(
            lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED
        )
        runtime.pump()
        assert runtime.coordinator.state.status is ExportStatus.COMPLETED
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_retry_of_provisional_media_is_admitted_by_the_quick_index(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    parent, _project, runtime, backend, owner, modes = _provisional_runtime(
        tmp_path,
        monkeypatch,
    )
    target = (tmp_path / "retry-provisional.mp4").resolve()

    try:
        _observation, first_job, error = runtime.start_export(_payload(target))
        assert error is None
        assert first_job is not None
        backend.fail(
            first_job,
            ExportBackendError(
                ExportBackendErrorCode.ENCODE_FAILED,
                "encoder failed",
                ExportPhase.RENDER,
            ),
        )
        _wait_until(
            lambda: runtime.coordinator.state.status is ExportStatus.ERROR
        )
        runtime.pump()

        _observation, second_job, error = runtime.retry_export(_payload(target))

        assert error is None
        assert second_job is not None and second_job != first_job
        assert CadenceProbeMode.FULL_SCAN not in modes
        assert len(backend.requests) == 2
        backend.complete(second_job)
        _wait_until(
            lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED
        )
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_failed_media_that_only_lacks_cadence_still_exports(
    tmp_path,
    monkeypatch,
) -> None:
    """A durable failure about whole-file cadence is not an Export blocker."""

    _app()
    project = _provisional_project(
        validation=MediaValidationRecord.failed(
            MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE
        )
    )
    parent, _project, runtime, backend, owner, modes = _provisional_runtime(
        tmp_path,
        monkeypatch,
        project=project,
    )
    target = (tmp_path / "failed-cadence.mp4").resolve()

    try:
        _observation, job_id, error = runtime.start_export(_payload(target))

        assert error is None
        assert job_id is not None
        assert CadenceProbeMode.FULL_SCAN not in modes
        assert project.get_asset("asset-1").validation.state is (
            MediaValidationState.FULL_SCAN_FAILED
        )
        assert len(backend.requests) == 1
        backend.complete(job_id)
        _wait_until(
            lambda: runtime.coordinator.state.status is ExportStatus.COMPLETED
        )
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()


def test_failed_media_that_cannot_be_consumed_still_blocks_export(
    tmp_path,
    monkeypatch,
) -> None:
    _app()
    project = _provisional_project(
        validation=MediaValidationRecord.failed(
            MediaValidationFailure.BINDING_MISMATCH
        )
    )
    parent, _project, runtime, backend, owner, _modes = _provisional_runtime(
        tmp_path,
        monkeypatch,
        project=project,
    )
    target = (tmp_path / "blocked.mp4").resolve()

    try:
        _observation, job_id, error = runtime.start_export(_payload(target))

        assert job_id is None
        assert error is not None
        assert error.code == "media_validation_failed"
        assert backend.requests == ()
    finally:
        runtime.close()
        owner.close()
        parent.deleteLater()
