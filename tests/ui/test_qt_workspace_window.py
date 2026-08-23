from __future__ import annotations

from movix.core import ProgramSettings, Time, create_project_semantic_snapshot
from tests.core.support import project_document_context
from tests.preflight.expected_media_support import expected_media_baseline

import importlib.util
import inspect
import threading
import time
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest

PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _ten_second_expected_media_baseline():
    baseline = expected_media_baseline()
    physical = replace(
        baseline.physical_streams[0],
        duration=Time.seconds(10),
    )
    return replace(baseline, physical_streams=(physical,))


@pytest.fixture(autouse=True)
def _confirm_default_program_settings(monkeypatch: pytest.MonkeyPatch):
    """Existing window tests explicitly confirm Landscape without blocking."""
    _app()
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt import product_shell
    from movix.ui.qt._workspace_program_settings import _ProgramSettingsDialog

    class _ConfirmedLandscapeDialog(_ProgramSettingsDialog):
        def exec(self):
            if not self.fields.rate_numerator.text():
                self.fields.rate_numerator.setText("30")
                self.fields.rate_denominator.setText("1")
            self.landscape.click()
            if not self.canvas_confirmed:
                self.confirm()
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        product_shell,
        "_ProgramSettingsDialog",
        _ConfirmedLandscapeDialog,
    )
    import movix.media.observation_owner as observation_owner
    from movix.media import AssetObservedMedia

    def observe_accepted_media(asset_id, _target, *, location, **_kwargs):
        assert location is not None
        return AssetObservedMedia(
            asset_id,
            location,
            _ten_second_expected_media_baseline(),
        )

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        observe_accepted_media,
    )


def _wait_until(predicate, *, timeout_ms: int = 5_000) -> None:
    app = _app()
    deadline = time.monotonic() + timeout_ms / 1_000
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Qt state")
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()


def _spin_qt_events(duration_ms: int) -> None:
    app = _app()
    deadline = time.monotonic() + duration_ms / 1_000
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)


def _dispose_window(window, app) -> None:
    if window._exit_driver.active:
        _wait_until(lambda: not window._exit_driver.active)
    if window._lifecycle_driver.active:
        _wait_until(lambda: not window._lifecycle_driver.active)
    window._lifecycle_driver.shutdown_if_idle()
    window.hide()
    window.deleteLater()
    app.processEvents()


def _dirty_tab(window, tab_id: str, *, width: int) -> None:
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.editing import (
        ProjectEditRequest,
        ProjectEditStatus,
        ReplaceProgramSettingsEdit,
    )

    runtime = window._tabs_by_id[tab_id]
    tab = next(item for item in window.workspace.observe().tabs if item.tab_id == tab_id)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                ReplaceProgramSettingsEdit(
                    ProgramSettings(
                        FrameRate(25, 1),
                        ProgramCanvas(width, 720, Fraction(1, 1)),
                    )
                ),
            ),
            name="Test program settings",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    runtime.view.set_view_model(
        window._timeline_drag_owner.build_view_model(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
        )
    )
    window._sync_from_workspace()


def _new_named_project(window, path: Path, display_name: str) -> None:
    from movix.app import NewWorkspaceProjectRequest
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings

    state = window.workspace.observe()
    result = window.workspace.new_project(
        NewWorkspaceProjectRequest(
            display_name,
            "Program",
            "Timeline",
            path.resolve(),
            False,
            ProgramSettings(
                FrameRate(25, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
            state.workspace_revision,
        )
    )
    assert result.status.value == "committed"
    window._accept_lifecycle(result)


def _media_ready_video_compiled_path(
    path: Path,
    *,
    project_id: str,
    sequence_id: str,
    program_settings: ProgramSettings,
) -> Path:
    from movix.compiler import compile_simple_plan
    from movix.core import Asset, ContainerStreamBinding, VideoStream
    from tests.compiler.test_simple_plan import make_plan

    plan = make_plan()
    plan["project"]["id"] = project_id
    plan["timeline"]["items"] = [
        item for item in plan["timeline"]["items"] if item["id"] == "clip-v1-001"
    ]
    plan["timeline"]["tracks"] = [
        track for track in plan["timeline"]["tracks"] if track["kind"] == "video"
    ]
    project = compile_simple_plan(
        plan,
        sequence_id=sequence_id,
        sequence_name="Program",
        program_settings=program_settings,
        project_document_context=project_document_context(path.resolve()),
    )
    current = project.get_asset("asset-camera-a")
    accepted = _ten_second_expected_media_baseline()
    physical = accepted.physical_streams[0]
    project._replace_asset(
        asset_id=current.id,
        replacement=Asset(
            id=current.id,
            name=current.name,
            semantic_media_target=current.semantic_media_target,
            expected_media_baseline=accepted,
            streams=(
                VideoStream(
                    id="video-0",
                    duration=physical.duration,
                    frame_rate=physical.frame_rate,
                    presentation_offset=physical.presentation_offset,
                    frame_rate_mode=physical.frame_rate_mode,
                    display_transform=physical.display_transform,
                    binding=ContainerStreamBinding(
                        physical.container_stream_index,
                        physical.kind,
                        physical.format_stream_id,
                    ),
                ),
            ),
            metadata=current.metadata,
        ),
    )
    project.save_json(path.resolve())
    return path.resolve()


def test_product_export_runtime_uses_router_program_canvas_and_global_slot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    window = WorkspaceWindow()
    backends: dict[str, FakeExportBackend] = {}

    def runtime_factory(**kwargs):
        backend = FakeExportBackend(auto_complete=False)
        backends[kwargs["tab_id"]] = backend
        return _WorkspaceExportRuntime(
            **kwargs,
            backend=backend,
            poll_interval_ms=5,
        )

    window._export_runtime_factory = runtime_factory
    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
    )
    paths = []
    for name in ("A", "B"):
        path = _media_ready_video_compiled_path(
            tmp_path / f"{name}.movix",
            project_id=f"project-{name.lower()}",
            sequence_id=f"sequence-{name.lower()}",
            program_settings=settings,
        )
        paths.append(path)
        opened = window.open_project(path)
        assert opened is not None and opened.status.value == "committed"

    state = window.workspace.observe()
    tab_a, tab_b = state.tabs
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_a.tab_id].page)
    target = (tmp_path / "program-a.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)

    panel_result = window._open_export_panel()
    assert panel_result is not None and panel_result.status.value == "effect_required"
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    assert not runtime_a.export_panel.isHidden()
    assert not runtime_a.export_panel._preset.isVisible()
    runtime_a.export_panel._start.click()
    job_id = backends[tab_a.tab_id].wait_until_running()
    runtime_a.export_runtime.pump()

    request = backends[tab_a.tab_id].requests[0]
    assert (request.plan.preset.video.width, request.plan.preset.video.height) == (
        1_080,
        1_920,
    )
    assert request.plan.preset.video.frame_rate == FrameRate(25)
    assert window.workspace.observe().export_slot.tab_id == tab_a.tab_id
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b.tab_id].page)
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    assert not runtime_b.export_panel._start.isEnabled()

    backends[tab_a.tab_id].complete(job_id)
    _wait_until(lambda: window.workspace.observe().export_slot.tab_id is None)
    assert runtime_b.export_panel._start.isEnabled()
    _dispose_window(window, app)


def test_export_action_hide_reopen_preserves_exact_active_job_slot_and_tab_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import (
        CommandId,
        CommandResultStatus,
        CommandShellEffectKind,
        WorkspaceCommandInvocation,
    )
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import ExportStatus, FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    class _RecordingExportBackend(FakeExportBackend):
        def __init__(self) -> None:
            super().__init__(auto_complete=False)
            self.cancel_calls: list[str] = []

        def cancel(self, job_id: str) -> None:
            self.cancel_calls.append(job_id)
            super().cancel(job_id)

    window = WorkspaceWindow()
    backends: dict[str, _RecordingExportBackend] = {}

    def runtime_factory(**kwargs):
        backend = _RecordingExportBackend()
        backends[kwargs["tab_id"]] = backend
        return _WorkspaceExportRuntime(
            **kwargs,
            backend=backend,
            poll_interval_ms=5,
        )

    window._export_runtime_factory = runtime_factory
    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    for name in ("A", "B"):
        path = _media_ready_video_compiled_path(
            tmp_path / f"panel-{name}.movix",
            project_id=f"panel-project-{name.lower()}",
            sequence_id=f"panel-sequence-{name.lower()}",
            program_settings=settings,
        )
        opened = window.open_project(path)
        assert opened is not None and opened.status.value == "committed"

    window.show()
    app.processEvents()
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    export_a = runtime_a.export_runtime
    export_b = runtime_b.export_runtime
    assert export_a is not None and export_b is not None
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()

    panel_results = []
    dispatch = window._command_router.dispatch

    def capture(invocation):
        result = dispatch(invocation)
        if invocation.command_id.value == "export.open_panel":
            panel_results.append(result)
        return result

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    panel_effect_calls = 0
    apply_panel = window._effect_executor._panel_callback

    def record_panel_effect(effect):
        nonlocal panel_effect_calls
        panel_effect_calls += 1
        return apply_panel(effect)

    window._effect_executor._panel_callback = record_panel_effect
    action = window._actions["export"]
    action.trigger()
    app.processEvents()
    assert not runtime_a.export_panel.isHidden()
    assert action.isChecked()

    target = (tmp_path / "active-panel-a.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    runtime_a.export_panel._start.click()
    backend_a = backends[tab_a.tab_id]
    job_id = backend_a.wait_until_running()
    export_a.pump()
    request = backend_a.requests[0]
    lease_id = export_a._lease_id
    slot = window.workspace.observe().export_slot
    assert lease_id is not None
    assert slot.tab_id == tab_a.tab_id
    assert slot.job_id == job_id

    first_video = max(1, request.plan.video_frame_count // 4)
    first_audio = (
        max(1, request.plan.audio_frame_count // 4)
        if request.plan.has_audio_stream
        else 0
    )
    backend_a.emit_progress(
        job_id,
        completed_video_frames=first_video,
        completed_audio_frames=first_audio,
    )
    export_a.pump()
    first_progress = runtime_a.export_panel.progress_value

    action.trigger()
    app.processEvents()
    assert runtime_a.export_panel.isHidden()
    assert not action.isChecked()
    assert export_a.coordinator.state.job_id == job_id
    assert export_a._lease_id == lease_id
    assert window.workspace.observe().export_slot == slot
    assert len(backend_a.requests) == 1
    assert backend_a.cancel_calls == []

    second_video = max(first_video + 1, request.plan.video_frame_count // 2)
    second_audio = (
        max(first_audio + 1, request.plan.audio_frame_count // 2)
        if request.plan.has_audio_stream
        else 0
    )
    backend_a.emit_progress(
        job_id,
        completed_video_frames=second_video,
        completed_audio_frames=second_audio,
    )
    export_a.pump()
    action.trigger()
    app.processEvents()
    assert not runtime_a.export_panel.isHidden()
    assert action.isChecked()
    assert runtime_a.export_panel.status_text == "正在导出启动时的工程版本…"
    assert runtime_a.export_panel.target_path == str(target)
    assert "冻结任务" in runtime_a.export_panel._job_canvas.text()
    assert export_a.coordinator.state.job_id == job_id
    assert runtime_a.export_panel.progress_value > first_progress
    assert len(backend_a.requests) == 1
    assert backend_a.cancel_calls == []

    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    assert runtime_b.export_panel.isHidden()
    assert not action.isChecked()
    assert export_b.coordinator.state.status is ExportStatus.IDLE
    action.trigger()
    app.processEvents()
    assert not runtime_b.export_panel.isHidden()
    assert action.isChecked()
    assert not runtime_a.export_panel.isHidden()
    assert runtime_b.export_panel.status_text == "尚未开始导出"
    assert runtime_b.export_panel.target_path == ""
    assert not runtime_b.export_panel._start.isEnabled()
    assert window.workspace.observe().export_slot == slot

    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    assert action.isChecked()
    assert export_a.coordinator.state.job_id == job_id
    backend_a.complete(job_id)
    _wait_until(lambda: window.workspace.observe().export_slot.tab_id is None)
    assert export_a.coordinator.receipt is not None
    assert Path(export_a.coordinator.receipt.target_path) == target
    output_snapshot = window._command_router.snapshot()
    output_result = window._command_router.dispatch(
        WorkspaceCommandInvocation(
            "active-panel-open-output",
            CommandId.EXPORT_OPEN_OUTPUT,
            output_snapshot.workspace_revision,
            target=output_snapshot.current_target,
        )
    )
    assert output_result.status is CommandResultStatus.EFFECT_REQUIRED
    assert output_result.shell_effect is not None
    assert output_result.shell_effect.kind is CommandShellEffectKind.OPEN_OUTPUT
    assert output_result.shell_effect.origin.target.tab_id == tab_a.tab_id
    assert output_result.shell_effect.output_path == target

    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    old_b_effect = panel_results[-1]
    effect_calls_before_close = panel_effect_calls
    assert window.close_current()
    app.processEvents()
    assert tab_b.tab_id not in window._tabs_by_id
    replay = window._effect_executor.consume(old_b_effect)
    assert replay.succeeded
    assert panel_effect_calls == effect_calls_before_close
    assert tab_b.tab_id not in window._tabs_by_id
    _dispose_window(window, app)


def test_product_active_export_close_wait_keeps_qt_responsive_until_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CloseTaskAction
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    window = WorkspaceWindow()
    backend = FakeExportBackend(auto_complete=False)
    window._export_runtime_factory = lambda **kwargs: _WorkspaceExportRuntime(
        **kwargs,
        backend=backend,
        poll_interval_ms=5,
    )
    path = _media_ready_video_compiled_path(
        tmp_path / "close-export.movix",
        project_id="project-close-export",
        sequence_id="sequence-close-export",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    monkeypatch.setattr(
        window,
        "_choose_export_path",
        lambda: (tmp_path / "close-export.mp4").resolve(),
    )
    monkeypatch.setattr(
        window,
        "_choose_close_task_action",
        lambda _decision, _tab: CloseTaskAction.WAIT,
    )
    runtime.export_panel._start.click()
    job_id = backend.wait_until_running()
    runtime.export_runtime.pump()

    closed_immediately = window.close_current()

    assert not closed_immediately
    assert len(window.workspace.observe().tabs) == 1
    assert window.workspace.observe().tabs[0].status.value == "closing"
    assert window._page_host.currentWidget() is window.tab_widget
    heartbeat = []
    from PySide6.QtCore import QTimer

    QTimer.singleShot(0, lambda: heartbeat.append(True))
    _wait_until(lambda: bool(heartbeat))
    backend.complete(job_id)
    _wait_until(lambda: window.workspace.observe().tabs == ())
    assert window.workspace.observe().export_slot.tab_id is None
    assert runtime.export_runtime.is_closed
    assert window._page_host.currentWidget() is window._welcome_page
    _dispose_window(window, app)


def test_preview_teardown_fail_once_retries_same_close_without_blocking_qt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QTimer
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "preview-retry.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    preview = window._tabs_by_id[tab.tab_id].preview_runtime
    real_teardown = preview.teardown_preview
    calls = []

    def fail_once() -> None:
        state = window.workspace.observe()
        if not state.tabs:
            real_teardown()
            return
        calls.append(state.tabs[0].operation_id)
        if len(calls) == 1:
            raise RuntimeError("Qt preview teardown failed once")
        real_teardown()

    monkeypatch.setattr(preview, "teardown_preview", fail_once)
    heartbeats = []
    timer = QTimer(window)
    timer.setInterval(1)
    timer.timeout.connect(lambda: heartbeats.append(len(calls)))
    timer.start()

    with pytest.raises(RuntimeError, match="Qt preview teardown failed once"):
        window.close_current()
    assert window.workspace.observe().tabs
    assert window._page_host.currentWidget() is window.tab_widget
    _wait_until(lambda: window.workspace.observe().tabs == ())

    timer.stop()
    assert len(calls) == 2
    assert calls[0] == calls[1]
    assert heartbeats
    assert preview.is_closed
    assert not window._lifecycle_driver.active
    assert window._page_host.currentWidget() is window._welcome_page
    _dispose_window(window, app)


def test_last_tab_close_cancel_keeps_editor_projection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtWidgets import QMessageBox
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "close-cancel.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args, **_kwargs: QMessageBox.StandardButton.Cancel,
    )

    assert not window.close_current()
    state = window.workspace.observe()
    assert tuple(item.tab_id for item in state.tabs) == (tab.tab_id,)
    assert state.tabs[0].status.value == "ready"
    assert window._page_host.currentWidget() is window.tab_widget
    assert window.tab_widget.count() == 1
    _dispose_window(window, app)


def test_last_tab_close_failure_keeps_editor_until_terminal_remove(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "close-fail.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    preview = window._tabs_by_id[tab.tab_id].preview_runtime
    monkeypatch.setattr(window, "_schedule_teardown_retry", lambda: None)
    monkeypatch.setattr(
        preview,
        "teardown_preview",
        lambda: (_ for _ in ()).throw(RuntimeError("terminal close failed")),
    )

    with pytest.raises(RuntimeError, match="terminal close failed"):
        window.close_current()

    state = window.workspace.observe()
    assert tuple(item.tab_id for item in state.tabs) == (tab.tab_id,)
    assert state.tabs[0].status.value == "closing"
    assert window._page_host.currentWidget() is window.tab_widget
    assert window.tab_widget.count() == 1
    _dispose_window(window, app)


def test_product_active_export_aggregate_exit_waits_then_closes_once(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import WorkspaceStatus
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    window = WorkspaceWindow()
    backend = FakeExportBackend(auto_complete=False)
    window._export_runtime_factory = lambda **kwargs: _WorkspaceExportRuntime(
        **kwargs,
        backend=backend,
        poll_interval_ms=5,
    )
    path = _media_ready_video_compiled_path(
        tmp_path / "exit-export.movix",
        project_id="project-exit-export",
        sequence_id="sequence-exit-export",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    window._choose_export_path = lambda: (tmp_path / "exit-export.mp4").resolve()
    runtime.export_panel._start.click()
    job_id = backend.wait_until_running()
    runtime.export_runtime.pump()
    records = []
    _install_scripted_exit_dialog(window, [{"accepted": True}], records)

    window._actions["exit"].trigger()
    _wait_until(
        lambda: window.workspace.observe().status is WorkspaceStatus.EXIT_PREPARING
        and not window._exit_driver.active
    )

    assert len(records) == 1
    assert records[0]["decision"].tabs[0].tasks
    assert len(window.workspace.observe().tabs) == 1
    assert window._page_host.currentWidget() is window.tab_widget
    backend.complete(job_id)
    _wait_until(
        lambda: window.workspace.observe().status is WorkspaceStatus.CLOSED
        and window._terminal_close_effect_consumed
    )
    assert window.workspace.observe().tabs == ()
    assert runtime.export_runtime.is_closed
    assert window._terminal_close_effect_consumed
    assert window._page_host.currentWidget() is window.tab_widget
    _dispose_window(window, app)


def _install_scripted_exit_dialog(window, scripts, records):
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt._workspace_exit_dialog import _WorkspaceExitDialog

    class _ScriptedWorkspaceExitDialog(_WorkspaceExitDialog):
        def __init__(self, decision, parent=None, **kwargs):
            super().__init__(decision, parent, **kwargs)
            if not scripts:
                raise AssertionError("unexpected aggregate Exit dialog")
            self._script = scripts.pop(0)
            self._record = {
                "decision": decision,
                "error_message": kwargs.get("error_message"),
                "return_only": kwargs.get("return_only", False),
                "plan": None,
            }
            records.append(self._record)

        def exec(self):
            configure = self._script.get("configure")
            if configure is not None:
                configure(self)
            return (
                QDialog.DialogCode.Accepted
                if self._script.get("accepted", False)
                else QDialog.DialogCode.Rejected
            )

        def build_plan(self):
            override = self._script.get("plan")
            plan = override(self.decision) if override is not None else super().build_plan()
            self._record["plan"] = plan
            return plan

    window._exit_dialog_factory = _ScriptedWorkspaceExitDialog


def test_workspace_window_binds_runtime_workspace_observer_once(tmp_path: Path) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    class _Observer:
        def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_caught_exception(self, **_kwargs) -> bool:
            return True

    class _Runtime:
        def __init__(self) -> None:
            self.observer = _Observer()
            self.calls = 0

        def _workspace_observer(self):
            self.calls += 1
            return self.observer

    runtime = _Runtime()
    window = WorkspaceWindow(_diagnostics_runtime=runtime)

    assert runtime.calls == 1
    assert window._diagnostics_runtime is runtime
    assert window._command_router._local_diagnostics_observer is runtime.observer
    window.new_project((tmp_path / "observer-preview.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    assert window._tabs_by_id[tab.tab_id].preview_runtime is not None
    assert (
        window._tabs_by_id[tab.tab_id].preview_runtime._diagnostics_observer
        is runtime.observer
    )
    _dispose_window(window, app)


@pytest.mark.parametrize(
    ("owner", "code", "expected"),
    (
        ("workspace", "workspace_path_invalid", "The project path is invalid."),
        ("project_storage", "document_write_failed", "The project could not be saved."),
        ("project_format", "project_format_invalid_json", "The project file is invalid."),
        (
            "project_format",
            "project_format_unsupported_schema",
            "The project file uses an unsupported schema.",
        ),
        (
            "project_format",
            "project_format_missing_field",
            "The project file format is invalid.",
        ),
        (
            "project_format",
            "project_format_unknown_field",
            "The project file format is invalid.",
        ),
        (
            "project_format",
            "project_format_invalid_field",
            "The project file format is invalid.",
        ),
        (
            "project_format",
            "project_format_reference_error",
            "The project file references unavailable data.",
        ),
        (
            "project_format",
            "project_format_model_invalid",
            "The project file contains invalid project data.",
        ),
        (
            "project_session",
            "project_session_publication_plan_mismatch",
            "The project publication plan is no longer valid.",
        ),
        (
            "project_storage",
            "unregistered_owner_code",
            "Workspace operation failed. Investigate this issue in Diagnostics.",
        ),
    ),
)
def test_workspace_command_ui_maps_owner_code_without_raw_message(
    owner: str,
    code: str,
    expected: str,
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import CommandId, CommandOwnerError
    from movix.app.project_session import (
        ProjectSessionError,
        ProjectSessionErrorCode,
    )
    from movix.app.project_storage import (
        ProjectStorageError,
        ProjectStorageErrorCode,
        ProjectStoragePhase,
    )
    from movix.app.workspace import (
        WorkspaceOperationError,
        WorkspaceOperationErrorCode,
        WorkspaceOperationPhase,
    )
    from movix.core import ProjectFormatError, ProjectFormatErrorCode
    from movix.ui.qt import WorkspaceWindow

    path = (tmp_path / "owner-error-project.movix").resolve()
    raw = f"RAW_OWNER_MESSAGE full_path={path} token=OWNER_TOKEN os=WIN32_PROVIDER"
    if owner == "workspace":
        error = WorkspaceOperationError(
            WorkspaceOperationErrorCode.PATH_INVALID,
            raw,
            WorkspaceOperationPhase.LOADING,
            "workspace-ui",
            operation_id="ui-workspace-op",
            path=path,
        )
        lifecycle_result = None
        operation_error = error
        owner_error = None
    elif owner == "project_storage":
        if code == "unregistered_owner_code":
            error = None
            lifecycle_result = None
            operation_error = None
            owner_error = SimpleNamespace(
                owner=owner,
                code=SimpleNamespace(value=code),
                message=raw,
            )
        else:
            error = ProjectStorageError(
                ProjectStorageErrorCode.WRITE_FAILED,
                raw,
                ProjectStoragePhase.WRITE,
                "ui-storage-op",
                path=path,
            )
            lifecycle_result = SimpleNamespace(error=error)
            operation_error = None
            owner_error = None
    elif owner == "project_format":
        error = ProjectFormatError(
            ProjectFormatErrorCode(code),
            raw,
            path=str(path),
        )
        lifecycle_result = SimpleNamespace(error=error)
        operation_error = None
        owner_error = CommandOwnerError(owner, code, raw, phase="lifecycle")
    else:
        error = ProjectSessionError(
            ProjectSessionErrorCode.PUBLICATION_PLAN_MISMATCH,
            raw,
            "prepublication",
            operation_id="ui-session-op",
            path=path,
        )
        lifecycle_result = SimpleNamespace(error=error)
        operation_error = None
        owner_error = None
    result = SimpleNamespace(
        operation_error=operation_error,
        owner_error=owner_error,
        lifecycle_result=lifecycle_result,
        continuation_rejection=None,
        command_rejection=None,
        command_id=CommandId.DOCUMENT_OPEN,
        origin=SimpleNamespace(target=None),
    )
    window = WorkspaceWindow()
    message = window._command_result_error_message(
        result,
        payload=SimpleNamespace(path=path),
    )

    if owner == "project_format":
        assert message == expected
    else:
        assert message == f"{path}: {expected}"
        assert str(path) in message
    assert "RAW_OWNER_MESSAGE" not in message
    assert "OWNER_TOKEN" not in message
    assert "WIN32_PROVIDER" not in message
    _dispose_window(window, app)


class _CaughtObservationRecorder:
    def __init__(self) -> None:
        self.observations = []

    def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
        return True

    def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
        return True

    def _observe_workspace_caught_exception(self, **kwargs) -> bool:
        self.observations.append(kwargs)
        return True


class _DiagnosticsRecorderRuntime:
    def __init__(self) -> None:
        self.observer = _CaughtObservationRecorder()

    def _workspace_observer(self):
        return self.observer


def test_lifecycle_late_error_keeps_exact_correlation_after_tab_removal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import (
        CloseProjectTabRequest,
        CommandId,
        WorkspaceCommandInvocation,
    )
    from movix.ui.qt._workspace_lifecycle_driver import (
        _LifecycleJob,
        _LifecycleJobKind,
    )
    from movix.ui.qt import WorkspaceWindow

    runtime = _DiagnosticsRecorderRuntime()
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    window.new_project((tmp_path / "late-lifecycle.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    target = window._target_for_tab(tab)
    project_id = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    ).observe().state.project_id
    snapshot = window._command_router.snapshot()
    invocation = WorkspaceCommandInvocation(
        "late-lifecycle-invocation",
        CommandId.DOCUMENT_CLOSE,
        snapshot.workspace_revision,
        target=target,
        payload=CloseProjectTabRequest(
            target.tab_id,
            target.session_id,
            snapshot.workspace_revision,
            target.expected_tab_revision,
            target.expected_session_revision,
            target.runtime_id,
            target.expected_runtime_revision,
            target.runtime_generation,
        ),
    )
    origin = window._command_router._capture_workspace_origin(invocation)
    correlation = window._command_router._workspace_diagnostic_correlation(
        origin,
        operation_id="late-lifecycle-operation",
        continuation_id="late-lifecycle-continuation",
        target=target,
    )
    assert window.close_current()
    assert window.workspace.observe().tabs == ()
    side_effects = []
    monkeypatch.setattr(
        window,
        "_schedule_teardown_retry",
        lambda: side_effects.append("retry"),
    )
    monkeypatch.setattr(
        window,
        "_sync_from_workspace",
        lambda: side_effects.append("sync"),
    )

    job = _LifecycleJob("late-lifecycle-flow", _LifecycleJobKind.CONTINUE, correlation)
    window._accept_lifecycle_worker_result(job, object())
    assert runtime.observer.observations == []
    window._accept_lifecycle_worker_error(
        job,
        RuntimeError("RAW_LATE_LIFECYCLE_MESSAGE full_path=C:\\late token=TOKEN"),
    )

    assert len(runtime.observer.observations) == 1
    observation = runtime.observer.observations[0]
    assert observation["code"] == "workspace_lifecycle_continue_failed"
    assert observation["lifecycle"] == "terminal"
    assert observation["late_discarded"] is True
    assert observation["origin"] == "workspace_lifecycle_driver"
    assert observation["invocation_id"] == origin.invocation_id
    assert observation["operation_id"] == correlation.operation_id
    assert observation["continuation_id"] == correlation.continuation_id
    assert observation["workspace_id"] == origin.workspace_id
    assert observation["workspace_revision"] == correlation.workspace_revision
    assert observation["tab_id"] == target.tab_id
    assert observation["session_id"] == target.session_id
    assert observation["runtime_id"] == target.runtime_id
    assert observation["runtime_generation"] == target.runtime_generation
    assert observation["project_id"] == project_id
    assert observation["project_revision"] == target.expected_project_revision
    assert observation["command_revision"] == target.expected_command_revision
    assert window._lifecycle_flows == {}
    assert side_effects == []
    _dispose_window(window, app)


def test_exit_late_error_is_debug_only_and_does_not_replay_after_outer_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import (
        CommandId,
        ExitWorkspaceRequest,
        WorkspaceCommandInvocation,
    )
    from movix.ui.qt._workspace_exit_driver import _ExitJob, _ExitJobKind
    from movix.ui.qt import WorkspaceWindow

    runtime = _DiagnosticsRecorderRuntime()
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    window.new_project((tmp_path / "late-exit.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    target = window._target_for_tab(tab)
    project_id = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    ).observe().state.project_id
    snapshot = window._command_router.snapshot()
    invocation = WorkspaceCommandInvocation(
        "late-exit-invocation",
        CommandId.APPLICATION_EXIT,
        snapshot.workspace_revision,
        payload=ExitWorkspaceRequest(snapshot.workspace_revision),
    )
    origin = window._command_router._capture_workspace_origin(invocation)
    correlation = window._command_router._workspace_diagnostic_correlation(
        origin,
        operation_id="late-exit-operation",
        continuation_id="late-exit-continuation",
        target=target,
    )
    assert window.close_current()
    assert window.workspace.observe().tabs == ()
    handled = []
    monkeypatch.setattr(
        window,
        "_handle_exit_runtime_failure",
        lambda *_args, **_kwargs: handled.append(True),
    )
    side_effects = []
    monkeypatch.setattr(
        window,
        "_drive_exit_state",
        lambda *_args, **_kwargs: side_effects.append("drive"),
    )

    job = _ExitJob(_ExitJobKind.PRIMARY, correlation)
    window._accept_exit_worker_result(job, object())
    assert runtime.observer.observations == []
    window._accept_exit_worker_error(
        job,
        RuntimeError("RAW_LATE_EXIT_MESSAGE full_path=C:\\late token=EXIT_TOKEN"),
    )

    assert len(runtime.observer.observations) == 1
    observation = runtime.observer.observations[0]
    assert observation["code"] == "workspace_exit_primary_continue_failed"
    assert observation["phase"] == "exit_primary_continue"
    assert observation["lifecycle"] == "terminal"
    assert observation["late_discarded"] is True
    assert observation["origin"] == "workspace_exit_driver"
    assert observation["invocation_id"] == origin.invocation_id
    assert observation["operation_id"] == correlation.operation_id
    assert observation["continuation_id"] == correlation.continuation_id
    assert observation["tab_id"] == target.tab_id
    assert observation["session_id"] == target.session_id
    assert observation["runtime_id"] == target.runtime_id
    assert observation["runtime_generation"] == target.runtime_generation
    assert observation["project_id"] == project_id
    assert observation["project_revision"] == target.expected_project_revision
    assert observation["command_revision"] == target.expected_command_revision
    assert handled == []
    assert side_effects == []
    _dispose_window(window, app)


def test_workspace_window_is_real_qmainwindow_with_native_multitab_actions(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMainWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    first = window.new_project((tmp_path / "a.movix").resolve())
    second = window.new_project((tmp_path / "b.movix").resolve())
    app.processEvents()

    assert isinstance(window, QMainWindow)
    assert window._command_router._workspace is window.workspace
    assert first is not None and second is not None
    assert window.tab_widget.count() == 2
    assert len(window.workspace.observe().tabs) == 2
    assert window._actions["save"].shortcut() == QKeySequence(
        QKeySequence.StandardKey.Save
    )
    from PySide6.QtWidgets import QMenuBar, QToolBar

    assert window.findChildren(QMenuBar) == []
    assert window.findChildren(QToolBar, "movix-main-toolbar") == []
    assert window._window_chrome.product_menu.actions()
    _dispose_window(window, app)


def test_real_two_tab_switch_coalesces_final_command_action_and_focus_projection(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "interaction-a.movix").resolve())
    window.new_project((tmp_path / "interaction-b.movix").resolve())
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    window.show()
    window.tab_widget.setCurrentWidget(runtime_a.page)
    runtime_a.view.setFocus()
    for _ in range(3):
        app.processEvents()

    observer = window._interaction_observer
    callback = observer._callback
    deliveries = []

    def record_final_observation() -> None:
        deliveries.append(observer.observe())
        callback()

    observer._callback = record_final_observation
    window.tab_widget.setCurrentWidget(runtime_b.page)
    for _ in range(3):
        app.processEvents()

    assert len(deliveries) == 1
    workspace_state = window.workspace.observe()
    command_state = window._command_router.snapshot()
    target = command_state.current_target
    assert workspace_state.current_tab_id == tab_b.tab_id
    assert window.tab_widget.currentWidget() is runtime_b.page
    assert target is not None and target.tab_id == tab_b.tab_id
    local_state = window._command_router.snapshot_for(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    assert local_state is not None
    focus_scope, modal_active, ime_composing = deliveries[0]
    assert local_state.focus_scope is focus_scope
    tab_projection = window._command_router._projection.tab_projection(target)
    assert tab_projection is not None
    assert tab_projection.interaction.modal_active is modal_active
    assert tab_projection.interaction.ime_composing is ime_composing
    for key, command_id in window._action_commands.items():
        action = window._actions[key]
        state = command_state.state_for(command_id)
        assert action.isVisible() is state.visible
        assert action.isEnabled() is state.enabled
        assert action.isChecked() is bool(state.checked)
    _dispose_window(window, app)


def test_workspace_window_composes_one_exact_preview_runtime_per_tab(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import AVPreviewCoordinator, CommandId, CommandResultStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "preview-a.movix").resolve())
    window.new_project((tmp_path / "preview-b.movix").resolve())
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    preview_a = runtime_a.preview_runtime
    preview_b = runtime_b.preview_runtime

    assert preview_a is not None and preview_b is not None
    _wait_until(lambda: preview_a.coordinator is not None)
    _wait_until(lambda: preview_b.coordinator is not None)
    assert preview_a is not preview_b
    assert isinstance(preview_a.coordinator, AVPreviewCoordinator)
    assert isinstance(preview_b.coordinator, AVPreviewCoordinator)
    assert preview_a.coordinator is not preview_b.coordinator
    assert preview_a.coordinator.project_id != preview_b.coordinator.project_id
    assert window._command_router._preview_runtimes == {
        tab_a.tab_id: preview_a,
        tab_b.tab_id: preview_b,
    }

    window.show()
    app.processEvents()
    dispatched = []
    dispatch = window._command_router.dispatch

    def capture(invocation):
        result = dispatch(invocation)
        dispatched.append((invocation, result))
        return result

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    runtime_b.preview_panel._play_button.setFocus()
    runtime_b.preview_panel._play_button.click()
    app.processEvents()

    assert len(dispatched) == 1
    invocation, result = dispatched[0]
    assert invocation.command_id is CommandId.PLAYBACK_TOGGLE
    assert invocation.target is not None
    assert invocation.target.tab_id == tab_b.tab_id
    assert result.status is CommandResultStatus.EXECUTED
    assert result.owner_error is None

    generation = preview_b.coordinator.state.generation
    _dirty_tab(window, tab_b.tab_id, width=1_280)
    _wait_until(lambda: preview_b.coordinator is not None)
    assert preview_b.coordinator.state.generation == 1
    assert preview_b.coordinator.program.semantics.header.canvas_intent.canvas.width_pixels == 1_280

    saved = window.save_current()
    assert saved is not None and saved.status.value == "committed"
    assert window.close_current()
    app.processEvents()
    assert preview_b.is_closed
    assert tab_b.tab_id not in window._command_router._preview_runtimes
    assert tab_a.tab_id in window._command_router._preview_runtimes
    _dispose_window(window, app)


def test_preview_current_switch_pauses_exact_origin_before_workspace_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "switch-a.movix").resolve())
    window.new_project((tmp_path / "switch-b.movix").resolve())
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    calls = []
    pause = runtime_a.preview_runtime.pause_for_foreground_loss

    def pause_exact_origin():
        calls.append(window.workspace.observe().current_tab_id)
        return pause()

    monkeypatch.setattr(
        runtime_a.preview_runtime,
        "pause_for_foreground_loss",
        pause_exact_origin,
    )
    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()

    assert calls == [tab_a.tab_id]
    assert window.workspace.observe().current_tab_id == tab_b.tab_id
    assert not runtime_a.preview_runtime.observe_preview().requested_playing
    assert not runtime_b.preview_runtime.observe_preview().requested_playing
    _dispose_window(window, app)


def test_exact_session_test_setup_edits_only_its_project_after_current_switch(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "a.movix").resolve())
    window.new_project((tmp_path / "b.movix").resolve())
    first, second = window.workspace.observe().tabs
    captured = window._tabs_by_id[first.tab_id]
    window.tab_widget.setCurrentWidget(window._tabs_by_id[second.tab_id].page)
    app.processEvents()

    _dirty_tab(window, first.tab_id, width=1_280)
    app.processEvents()

    first_session = window.workspace.get_project_session(
        tab_id=first.tab_id, session_id=first.session_id
    )
    second_session = window.workspace.get_project_session(
        tab_id=second.tab_id, session_id=second.session_id
    )
    assert first_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_280
    assert second_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920
    assert window.workspace.observe().current_tab_id == second.tab_id

    window.tab_widget.setCurrentWidget(captured.page)
    app.processEvents()
    saved = window.save_current()
    assert saved is not None and saved.status.value == "committed"
    _dispose_window(window, app)


def test_workspace_window_opens_saved_v03_project(tmp_path: Path) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    path = (tmp_path / "round-trip.movix").resolve()
    first = WorkspaceWindow()
    first.new_project(path)
    _dispose_window(first, app)

    reopened = WorkspaceWindow()
    result = reopened.open_project(path)
    app.processEvents()

    assert result is not None and result.status.value == "committed"
    assert reopened.tab_widget.count() == 1
    assert reopened.workspace.observe().tabs[0].path == path
    _dispose_window(reopened, app)


def test_open_preserves_persisted_project_name_instead_of_path_stem(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    path = (tmp_path / "different-file-name.movix").resolve()
    writer = WorkspaceWindow()
    _new_named_project(writer, path, "Persisted Project Name")
    _dispose_window(writer, app)

    reopened = WorkspaceWindow()
    result = reopened.open_project(path)
    app.processEvents()

    assert result is not None and result.status.value == "committed"
    tab = reopened.workspace.observe().tabs[0]
    project = reopened.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    ).observe().project
    assert project.name == "Persisted Project Name"
    assert tab.display_name == "Persisted Project Name"
    assert reopened.tab_widget.tabText(0) == "Persisted Project Name"
    _dispose_window(reopened, app)


def test_timeline_selection_publishes_one_tab_envelope_and_revokes_on_close(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "selection-envelope.movix",
        project_id="project-selection-envelope",
        sequence_id="sequence-selection-envelope",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"

    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    owner = runtime.render_owner
    initial = owner.envelope
    assert initial is not None
    assert initial.selection_visual.clips == ()
    assert initial.selection_visual.pairs == ()
    assert runtime.view.timeline_scene._projection is owner.projection
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before_session = session.observe()
    before_project = create_project_semantic_snapshot(before_session.project)
    before_history = before_session.editing.history
    before_dirty = before_session.state.is_dirty
    before_playhead = initial.snapshot.playhead

    runtime.view.timeline_scene.select_clip("clip-v1-001")
    app.processEvents()

    envelope = owner.envelope
    assert envelope is not None
    assert envelope.render_generation > initial.render_generation
    assert tuple(
        (item.visual_key, item.tokens)
        for item in envelope.selection_visual.clips
    ) == (("clip-00000000", frozenset({"selected", "primary"})),)
    assert envelope.selection_visual.pairs == ()
    assert "clip-v1-001" not in repr(envelope)
    assert runtime.view.timeline_scene._projection is owner.projection
    assert runtime.view.timeline_scene.selected_clip_id == "clip-v1-001"

    command_projection = window._command_router._projection.tab_projection(
        window._target_for_tab(tab)
    )
    assert command_projection is not None
    assert command_projection.interaction.selection.selected_clip_ids == (
        "clip-v1-001",
    )
    assert envelope.selection_correlation == (
        command_projection.interaction.selection.selection_correlation
    )
    after_session = session.observe()
    assert create_project_semantic_snapshot(after_session.project) == before_project
    assert after_session.editing.history == before_history
    assert after_session.state.is_dirty is before_dirty
    assert envelope.snapshot.playhead is before_playhead

    assert window.close_current()
    _wait_until(lambda: tab.tab_id not in window._tabs_by_id)
    assert owner.envelope is None
    assert runtime.view.timeline_scene._render_envelope is None
    _dispose_window(window, app)


def test_timeline_render_projects_router_playhead_without_project_mutation(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    assert window.new_project((tmp_path / "playhead-projection.movix").resolve()) is not None
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    initial = runtime.render_owner.envelope
    assert initial is not None
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_generation = initial.render_generation

    target = window._target_for_tab(tab)
    window._command_router.update_interaction(
        target=target,
        playhead=Time.seconds(1),
    )
    tab = window.workspace.observe().tabs[0]
    assert window._publish_timeline_render(runtime, tab)
    envelope = runtime.render_owner.envelope
    assert envelope is not None
    assert envelope.render_generation == before_generation + 1
    assert envelope.snapshot.playhead.label == "1s"
    assert envelope.snapshot.playhead.temporal_token == "after_eos"
    assert runtime.view.timeline_scene._playhead_item is not None
    assert (
        runtime.view.timeline_scene._playhead_item._visual
        is envelope.snapshot.playhead
    )

    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty == before.state.is_dirty
    _dispose_window(window, app)


def test_preview_seek_callback_projects_accepted_video_time_to_timeline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_preview import PyAVVideoDecoderAdapter

    monkeypatch.setattr(
        PyAVVideoDecoderAdapter,
        "request",
        lambda _decoder, _request: None,
    )

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    window = WorkspaceWindow()
    path_a = _media_ready_video_compiled_path(
        tmp_path / "seek-owner-a.movix",
        project_id="project-seek-owner-a",
        sequence_id="sequence-seek-owner-a",
        program_settings=settings,
    )
    path_b = _media_ready_video_compiled_path(
        tmp_path / "seek-owner-b.movix",
        project_id="project-seek-owner-b",
        sequence_id="sequence-seek-owner-b",
        program_settings=settings,
    )
    assert window.open_project(path_a) is not None
    assert window.open_project(path_b) is not None

    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    preview_a = runtime_a.preview_runtime
    preview_b = runtime_b.preview_runtime
    assert preview_a is not None and preview_b is not None
    _wait_until(lambda: preview_a.coordinator is not None)
    _wait_until(lambda: preview_b.coordinator is not None)
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()

    session_a = window.workspace.get_project_session(
        tab_id=tab_a.tab_id,
        session_id=tab_a.session_id,
    )
    before = session_a.observe()
    before_project = create_project_semantic_snapshot(before.project)
    requested = Time(1_001, 1_000)

    runtime_a.preview_panel.seek_requested.emit(requested)
    app.processEvents()

    accepted = preview_a.observe_preview()
    assert accepted.video_time == Time.seconds(1)
    assert accepted.video_time != requested
    command_projection = window._command_router._projection.tab_projection(
        window._target_for_tab(tab_a)
    )
    assert command_projection is not None
    assert command_projection.playhead == accepted.video_time
    envelope = runtime_a.render_owner.envelope
    assert envelope is not None
    assert envelope.snapshot.playhead.label == "1s"
    assert runtime_a.view.timeline_scene._playhead_item is not None
    assert (
        runtime_a.view.timeline_scene._playhead_item._visual
        is envelope.snapshot.playhead
    )

    after = session_a.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty == before.state.is_dirty
    assert runtime_a.project_revision == before.state.project_revision

    a_observation_before_stale = preview_a.observe_preview()
    a_envelope_before_stale = runtime_a.render_owner.envelope
    b_observation_before_stale = preview_b.observe_preview()
    b_envelope_before_stale = runtime_b.render_owner.envelope
    window.tab_widget.setCurrentWidget(runtime_b.page)
    b_pending_envelope = runtime_b.render_owner.envelope
    assert b_pending_envelope is not None
    assert b_pending_envelope is not b_envelope_before_stale
    assert {
        visual.token
        for visual in b_pending_envelope.snapshot.resource_visuals
    } == {"pending"}
    app.processEvents()

    runtime_a.preview_panel.seek_requested.emit(Time.seconds(2))
    app.processEvents()

    assert (
        preview_a.observe_preview().video_time
        == a_observation_before_stale.video_time
    )
    assert preview_a.observe_preview().runtime_generation == (
        a_observation_before_stale.runtime_generation
    )
    assert runtime_a.render_owner.envelope is a_envelope_before_stale
    assert (
        preview_b.observe_preview().video_time
        == b_observation_before_stale.video_time
    )
    assert preview_b.observe_preview().runtime_generation == (
        b_observation_before_stale.runtime_generation
    )
    assert runtime_b.render_owner.envelope is not b_envelope_before_stale
    stale_after = session_a.observe()
    assert create_project_semantic_snapshot(stale_after.project) == before_project
    assert stale_after.editing.history == before.editing.history
    assert stale_after.state.project_revision == before.state.project_revision
    assert stale_after.state.is_dirty == before.state.is_dirty
    assert runtime_a.project_revision == before.state.project_revision
    _dispose_window(window, app)


@pytest.mark.parametrize("transition", ("new", "open"))
def test_timeline_resource_state_follows_new_and_open_current_tab(
    tmp_path: Path,
    transition: str,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    window = WorkspaceWindow()
    path_a = _media_ready_video_compiled_path(
        tmp_path / "resource-state-a.movix",
        project_id="project-resource-state-a",
        sequence_id="sequence-resource-state-a",
        program_settings=settings,
    )
    path_b = _media_ready_video_compiled_path(
        tmp_path / "resource-state-b.movix",
        project_id="project-resource-state-b",
        sequence_id="sequence-resource-state-b",
        program_settings=settings,
    )
    opened = window.open_project(path_a)
    assert opened is not None and opened.status.value == "committed"
    tab_a = window.workspace.observe().tabs[0]
    runtime_a = window._tabs_by_id[tab_a.tab_id]

    if transition == "new":
        result = window.new_project(
            (tmp_path / "resource-state-new.movix").resolve()
        )
    else:
        result = window.open_project(path_b)
    assert result is not None and result.status.value == "committed"

    state = window.workspace.observe()
    assert len(state.tabs) == 2
    assert state.current_tab_id == state.tabs[1].tab_id
    runtime_b = window._tabs_by_id[state.tabs[1].tab_id]
    resource_a = runtime_a.timeline_resource_runtime
    resource_b = runtime_b.timeline_resource_runtime
    assert resource_a is not None and resource_b is not None
    assert not resource_a.is_active
    assert resource_a.subscription is None
    assert resource_a.accepted_evidence is None
    assert resource_b.is_active
    assert resource_b.plan is not None
    assert sum(
        int(
            runtime.timeline_resource_runtime is not None
            and runtime.timeline_resource_runtime.is_active
        )
        for runtime in window._tabs_by_id.values()
    ) == 1
    _dispose_window(window, app)


def test_timeline_resource_successor_reactivates_once_after_current_close(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import _workspace_timeline_resource as resource_module

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    original_activate = resource_module._WorkspaceTimelineResourceRuntime.activate
    activations: list[str] = []

    def record_activate(runtime, project, project_revision):
        activations.append(runtime._tab_id)
        return original_activate(runtime, project, project_revision)

    monkeypatch.setattr(
        resource_module._WorkspaceTimelineResourceRuntime,
        "activate",
        record_activate,
    )
    window = WorkspaceWindow()
    for name in ("a", "b"):
        path = _media_ready_video_compiled_path(
            tmp_path / f"resource-close-{name}.movix",
            project_id=f"project-resource-close-{name}",
            sequence_id=f"sequence-resource-close-{name}",
            program_settings=settings,
        )
        opened = window.open_project(path)
        assert opened is not None and opened.status.value == "committed"

    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    resource_a = runtime_a.timeline_resource_runtime
    resource_b = runtime_b.timeline_resource_runtime
    assert resource_a is not None and resource_b is not None
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    assert window.workspace.observe().current_tab_id == tab_a.tab_id
    assert resource_a.is_active
    assert not resource_b.is_active
    activations.clear()

    assert window.close_current()
    _wait_until(lambda: tab_a.tab_id not in window._tabs_by_id)
    _wait_until(lambda: resource_b.accepted_evidence is not None)
    assert activations == [tab_b.tab_id]
    assert window.workspace.observe().current_tab_id == tab_b.tab_id
    assert resource_b.is_active
    assert resource_b.subscription is None
    assert resource_a.is_closed
    assert window.workspace.media_observation_owner.active_batch_count == 0
    assert sum(
        int(
            runtime.timeline_resource_runtime is not None
            and runtime.timeline_resource_runtime.is_active
        )
        for runtime in window._tabs_by_id.values()
    ) == 1
    _dispose_window(window, app)


def test_timeline_resource_late_old_delivery_cannot_reactivate_closed_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import _workspace_timeline_resource as resource_module

    original_accept = (
        resource_module._WorkspaceTimelineResourceRuntime._accept_delivery
    )
    held: list[tuple[object, object]] = []
    hold_initial = True

    def hold_initial_delivery(runtime, delivery):
        if hold_initial:
            held.append((runtime, delivery))
            return
        original_accept(runtime, delivery)

    monkeypatch.setattr(
        resource_module._WorkspaceTimelineResourceRuntime,
        "_accept_delivery",
        hold_initial_delivery,
    )
    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    window = WorkspaceWindow()
    path_a = _media_ready_video_compiled_path(
        tmp_path / "resource-late-a.movix",
        project_id="project-resource-late-a",
        sequence_id="sequence-resource-late-a",
        program_settings=settings,
    )
    path_b = _media_ready_video_compiled_path(
        tmp_path / "resource-late-b.movix",
        project_id="project-resource-late-b",
        sequence_id="sequence-resource-late-b",
        program_settings=settings,
    )
    opened = window.open_project(path_a)
    assert opened is not None and opened.status.value == "committed"
    _wait_until(lambda: len(held) == 1)
    tab_a = window.workspace.observe().tabs[0]
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    resource_a = runtime_a.timeline_resource_runtime
    assert resource_a is not None and resource_a.subscription is not None
    hold_initial = False

    opened = window.open_project(path_b)
    assert opened is not None and opened.status.value == "committed"
    tab_b = window.workspace.observe().tabs[1]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    resource_b = runtime_b.timeline_resource_runtime
    assert resource_b is not None
    _wait_until(lambda: resource_b.accepted_evidence is not None)
    before_late = runtime_b.render_owner.envelope
    assert before_late is not None
    assert not resource_a.is_active
    assert resource_a.subscription is None

    late_runtime, late_delivery = held[0]
    original_accept(late_runtime, late_delivery)
    app.processEvents()

    assert resource_a.accepted_evidence is None
    assert runtime_b.render_owner.envelope is before_late
    assert window.workspace.observe().current_tab_id == tab_b.tab_id
    _dispose_window(window, app)


def test_timeline_press_reacquires_item_after_selection_envelope_rebuild(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtCore import QPointF
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "selection-press-rebuild.movix",
        project_id="project-selection-press-rebuild",
        sequence_id="sequence-selection-press-rebuild",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"

    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    scene = runtime.view.timeline_scene
    original_item = scene._clip_items["clip-v1-001"]
    center = original_item.sceneBoundingRect().center()
    press = QPointF(round(center.x()), round(center.y()))

    assert scene.handle_mouse_press(press)
    assert scene.selected_clip_id == "clip-v1-001"
    assert scene._drag_state is not None
    assert scene._drag_state.visual_key == "clip-00000000"
    assert not hasattr(scene._drag_state, "item")
    assert scene._clip_items["clip-v1-001"] is not original_item

    assert scene.handle_mouse_release(press) is None
    app.processEvents()
    _dispose_window(window, app)


def test_timeline_drag_overlay_esc_keeps_runtime_state_and_viewport_projection(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "drag-overlay-esc.movix",
        project_id="project-drag-overlay-esc",
        sequence_id="sequence-drag-overlay-esc",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    window.show()
    app.processEvents()

    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    scene = runtime.view.timeline_scene
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_history = before.editing.history
    before_project_revision = before.state.project_revision
    before_dirty = before.state.is_dirty

    scene.select_clip("clip-v1-001")
    app.processEvents()
    selected = runtime.render_owner.envelope
    assert selected is not None
    point = scene._clip_items["clip-v1-001"].sceneBoundingRect().center()
    assert scene.handle_mouse_press(point)
    assert scene.handle_mouse_move(QPointF(point.x() + 24, point.y()))
    active = runtime.render_owner.envelope
    assert active is not None
    assert active.drag_overlay.clips
    assert active.selection_visual.clips
    assert active.snapshot.playhead is selected.snapshot.playhead
    assert active.viewport_visual is selected.viewport_visual
    assert runtime.view._accepted_render_envelope is active

    emitted: list[object] = []
    scene.move_intent_created.connect(emitted.append)
    runtime.view.setFocus()
    QTest.keyClick(runtime.view, Qt.Key.Key_Escape)
    app.processEvents()

    assert not scene.has_active_drag
    assert runtime.drag_binding is None
    cleared = runtime.render_owner.envelope
    assert cleared is not None
    assert cleared.drag_overlay.clips == ()
    assert runtime.view._accepted_render_envelope is cleared
    assert emitted == []
    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before_history
    assert after.state.project_revision == before_project_revision
    assert after.state.is_dirty is before_dirty
    _dispose_window(window, app)


def test_timeline_drag_overlay_release_commits_once_after_visual_clear(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtCore import QPointF
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "drag-overlay-release.movix",
        project_id="project-drag-overlay-release",
        sequence_id="sequence-drag-overlay-release",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    scene = runtime.view.timeline_scene
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_history_cursor = before.editing.history.cursor
    before_revision = before.state.project_revision
    before_dirty = before.state.is_dirty
    emitted: list[object] = []
    scene.move_intent_created.connect(emitted.append)

    point = scene._clip_items["clip-v1-001"].sceneBoundingRect().center()
    assert scene.handle_mouse_press(point)
    assert scene.handle_mouse_move(QPointF(point.x() + 24, point.y()))
    active = runtime.render_owner.envelope
    assert active is not None and active.drag_overlay.clips
    during = session.observe()
    assert create_project_semantic_snapshot(during.project) == before_project
    assert during.editing.history.cursor == before_history_cursor
    assert during.state.project_revision == before_revision
    assert during.state.is_dirty is before_dirty

    intent = scene.handle_mouse_release(QPointF(point.x() + 24, point.y()))
    app.processEvents()
    assert intent is not None
    assert len(emitted) == 1
    assert runtime.drag_binding is None
    envelope = runtime.render_owner.envelope
    assert envelope is not None
    assert envelope.drag_overlay.clips == ()
    after = session.observe()
    assert after.editing.history.cursor == before_history_cursor + 1
    assert after.state.project_revision > before_revision
    assert after.state.is_dirty is True
    _dispose_window(window, app)


def test_timeline_drag_overlay_tab_switch_and_close_revoke_without_mutation(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtCore import QPointF
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path_a = _media_ready_video_compiled_path(
        tmp_path / "drag-overlay-a.movix",
        project_id="project-drag-overlay-a",
        sequence_id="sequence-drag-overlay-a",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    path_b = _media_ready_video_compiled_path(
        tmp_path / "drag-overlay-b.movix",
        project_id="project-drag-overlay-b",
        sequence_id="sequence-drag-overlay-b",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    assert window.open_project(path_a) is not None
    assert window.open_project(path_b) is not None
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    session_a = window.workspace.get_project_session(
        tab_id=tab_a.tab_id,
        session_id=tab_a.session_id,
    )
    before_a = session_a.observe()
    before_project_a = create_project_semantic_snapshot(before_a.project)
    before_history_a = before_a.editing.history
    before_revision_a = before_a.state.project_revision
    before_dirty_a = before_a.state.is_dirty

    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    scene_a = runtime_a.view.timeline_scene
    point_a = scene_a._clip_items["clip-v1-001"].sceneBoundingRect().center()
    assert scene_a.handle_mouse_press(point_a)
    assert scene_a.handle_mouse_move(QPointF(point_a.x() + 24, point_a.y()))
    assert runtime_a.render_owner.envelope is not None
    assert runtime_a.render_owner.envelope.drag_overlay.clips

    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    assert not scene_a.has_active_drag
    assert runtime_a.drag_binding is None
    assert runtime_a.render_owner.envelope is not None
    assert runtime_a.render_owner.envelope.drag_overlay.clips == ()
    after_switch = session_a.observe()
    assert create_project_semantic_snapshot(after_switch.project) == before_project_a
    assert after_switch.editing.history == before_history_a
    assert after_switch.state.project_revision == before_revision_a
    assert after_switch.state.is_dirty is before_dirty_a

    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    scene_a = runtime_a.view.timeline_scene
    point_a = scene_a._clip_items["clip-v1-001"].sceneBoundingRect().center()
    assert scene_a.handle_mouse_press(point_a)
    assert scene_a.handle_mouse_move(QPointF(point_a.x() + 24, point_a.y()))
    assert window.close_current()
    _wait_until(lambda: tab_a.tab_id not in window._tabs_by_id)
    assert runtime_a.render_owner.envelope is None
    assert runtime_a.view.timeline_scene._render_envelope is None
    after_close = session_a.observe()
    assert after_close.project is None
    assert after_close.editing.history == before_history_a
    assert after_close.state.project_revision == before_revision_a
    assert after_close.state.is_dirty is before_dirty_a
    assert tab_b.tab_id in window._tabs_by_id
    _dispose_window(window, app)


def test_timeline_viewport_is_per_tab_and_current_tab_gated(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.core import TimeRange
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
        _TimelineViewportProposal,
    )

    window = WorkspaceWindow()
    assert window.new_project((tmp_path / "viewport-a.movix").resolve()) is not None
    assert window.new_project((tmp_path / "viewport-b.movix").resolve()) is not None
    first, second = window.workspace.observe().tabs
    first_runtime = window._tabs_by_id[first.tab_id]
    second_runtime = window._tabs_by_id[second.tab_id]
    assert first_runtime.view._direct_render_owner is None
    assert second_runtime.view._direct_render_owner is None

    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()
    assert window.workspace.observe().current_tab_id == first.tab_id
    first_envelope = first_runtime.render_owner.envelope
    assert first_envelope is not None
    first_payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(3, 2),
        offset=(Fraction(40, 1), Fraction(12, 1)),
        logical_viewport_size=(Fraction(720, 1), Fraction(420, 1)),
        normalized_dpr=Fraction(5, 4),
        visible_time_range=TimeRange(
            Time.seconds(Fraction(4, 10)),
            Time.seconds(Fraction(24, 10)),
        ),
    )
    first_proposal = _TimelineViewportProposal(
        payload=first_payload,
        tab_id=first_envelope.tab_id,
        session_id=first_envelope.session_id,
        runtime_id=first_envelope.runtime_id,
        runtime_generation=first_envelope.runtime_generation,
        base_viewport_revision=first_envelope.viewport_revision,
        renderer_epoch=first_envelope.renderer_epoch,
        render_generation=first_envelope.render_generation,
    )
    assert window._accept_timeline_viewport(first_runtime, first_proposal)
    accepted_first = first_runtime.render_owner.envelope
    assert accepted_first is not None
    assert accepted_first.viewport is first_payload
    assert first_runtime.view._applied_viewport_visual is accepted_first.viewport_visual
    assert accepted_first.viewport_visual.pixel_scroll_offset == (
        Fraction(60, 1),
        Fraction(12, 1),
    )

    window.tab_widget.setCurrentWidget(second_runtime.page)
    app.processEvents()
    assert window.workspace.observe().current_tab_id == second.tab_id
    assert not first_runtime.viewport_acceptance_open
    assert window._accept_timeline_viewport(first_runtime, first_proposal) is False
    assert first_runtime.render_owner.envelope is accepted_first

    second_envelope = second_runtime.render_owner.envelope
    assert second_envelope is not None
    second_payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(4, 3),
        offset=(Fraction(8, 1), Fraction(6, 1)),
        logical_viewport_size=(Fraction(640, 1), Fraction(360, 1)),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(
            Time.seconds(Fraction(1, 5)),
            Time.seconds(Fraction(2, 1)),
        ),
    )
    second_proposal = _TimelineViewportProposal(
        payload=second_payload,
        tab_id=second_envelope.tab_id,
        session_id=second_envelope.session_id,
        runtime_id=second_envelope.runtime_id,
        runtime_generation=second_envelope.runtime_generation,
        base_viewport_revision=second_envelope.viewport_revision,
        renderer_epoch=second_envelope.renderer_epoch,
        render_generation=second_envelope.render_generation,
    )
    assert window._accept_timeline_viewport(second_runtime, second_proposal)

    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()
    assert window.workspace.observe().current_tab_id == first.tab_id
    assert first_runtime.viewport_acceptance_open
    assert first_runtime.render_owner.envelope is not None
    assert first_runtime.render_owner.envelope.viewport is first_payload

    assert window.close_current()
    _wait_until(lambda: first.tab_id not in window._tabs_by_id)
    assert not first_runtime.viewport_acceptance_open
    assert first_runtime.render_owner.envelope is None
    assert window._accept_timeline_viewport(first_runtime, first_proposal) is False
    _dispose_window(window, app)


def test_timeline_viewport_resize_and_zoom_use_accepted_scalar_envelopes(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    assert window.new_project((tmp_path / "viewport-adapter.movix").resolve()) is not None
    window.show()
    app.processEvents()
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    initial = runtime.render_owner.envelope
    assert initial is not None

    runtime.view.resize(900, 500)
    app.processEvents()
    resized = runtime.render_owner.envelope
    assert resized is not None
    assert resized.viewport_revision > initial.viewport_revision
    assert resized.viewport.logical_width == Fraction(runtime.view.viewport().width(), 1)
    assert resized.viewport.logical_height == Fraction(runtime.view.viewport().height(), 1)
    assert runtime.view._applied_viewport_visual is resized.viewport_visual

    runtime.view.zoom_in()
    app.processEvents()
    zoomed = runtime.render_owner.envelope
    assert zoomed is not None
    assert zoomed.viewport.horizontal_scale == (
        resized.viewport.horizontal_scale * Fraction(6, 5)
    )
    assert zoomed.viewport_revision == resized.viewport_revision + 1
    assert runtime.view._applied_viewport_visual is zoomed.viewport_visual
    assert zoomed.viewport_visual.scale_x == zoomed.viewport.horizontal_scale
    assert runtime.view.transform().m22() == 1.0
    assert runtime.view.transform().m11() == float(zoomed.viewport.horizontal_scale)
    _dispose_window(window, app)


def test_undo_redo_qactions_dispatch_once_without_coordinator_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app()
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMenu, QToolBar
    from movix.app import CommandId, TimelineEditCoordinator
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "undo-redo.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    _dirty_tab(window, tab.tab_id, width=1_280)

    assert not hasattr(TimelineEditCoordinator, "undo")
    assert not hasattr(TimelineEditCoordinator, "redo")
    dispatched = []
    dispatch = window._command_router.dispatch

    def dispatch_once(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", dispatch_once)
    undo_action = window._actions["undo"]
    redo_action = window._actions["redo"]
    edit_menu = window._window_chrome.edit_menu
    assert undo_action in edit_menu.actions()
    assert redo_action in edit_menu.actions()
    assert not window.findChildren(QToolBar, "movix-main-toolbar")
    assert undo_action.shortcut() == QKeySequence(QKeySequence.StandardKey.Undo)
    assert redo_action.shortcut() == QKeySequence(QKeySequence.StandardKey.Redo)

    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    assert session.observe().editing.history.cursor == 1
    undo_action.trigger()
    app.processEvents()
    assert [item.command_id for item in dispatched] == [CommandId.EDIT_UNDO]
    assert session.observe().editing.history.cursor == 0
    assert session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920

    redo_action.trigger()
    app.processEvents()
    assert [item.command_id for item in dispatched] == [
        CommandId.EDIT_UNDO,
        CommandId.EDIT_REDO,
    ]
    assert session.observe().editing.history.cursor == 1
    assert session.observe().project.sequence.program_settings.canvas.width_pixels == 1_280

    window.save_current()
    _dispose_window(window, app)


def test_delayed_exact_undo_stays_on_captured_tab_and_refreshes_only_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app()
    from movix.app import CommandId, CommandResultStatus
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt.timeline_view import TimelineView

    window = WorkspaceWindow()
    window.new_project((tmp_path / "a.movix").resolve())
    window.new_project((tmp_path / "b.movix").resolve())
    first, second = window.workspace.observe().tabs
    first_runtime = window._tabs_by_id[first.tab_id]
    second_runtime = window._tabs_by_id[second.tab_id]
    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()
    _dirty_tab(window, first.tab_id, width=1_280)
    captured = window._create_current_edit_invocation(CommandId.EDIT_UNDO)
    window.tab_widget.setCurrentWidget(second_runtime.page)
    app.processEvents()

    refreshed = []
    set_view_model = TimelineView.set_view_model

    def record_refresh(view, view_model):
        refreshed.append(view)
        return set_view_model(view, view_model)

    monkeypatch.setattr(TimelineView, "set_view_model", record_refresh)
    result = window._dispatch_edit_invocation(captured)
    app.processEvents()

    assert result.status is CommandResultStatus.EXECUTED
    assert result.origin.target == captured.target
    assert window.workspace.observe().current_tab_id == second.tab_id
    assert refreshed == [first_runtime.view]
    first_session = window.workspace.get_project_session(
        tab_id=first.tab_id, session_id=first.session_id
    )
    second_session = window.workspace.get_project_session(
        tab_id=second.tab_id, session_id=second.session_id
    )
    assert first_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920
    assert second_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920
    _dispose_window(window, app)


def test_stale_exact_undo_is_typed_and_has_no_side_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app()
    from movix.app import (
        CommandId,
        CommandResultStatus,
        WorkspaceCommandRejectionCode,
    )
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt.timeline_view import TimelineView

    window = WorkspaceWindow()
    window.new_project((tmp_path / "stale-a.movix").resolve())
    window.new_project((tmp_path / "stale-b.movix").resolve())
    first, second = window.workspace.observe().tabs
    first_runtime = window._tabs_by_id[first.tab_id]
    second_runtime = window._tabs_by_id[second.tab_id]
    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()

    for width in (1_280, 1_024):
        _dirty_tab(window, first.tab_id, width=width)
        if width == 1_280:
            captured = window._create_current_edit_invocation(CommandId.EDIT_UNDO)

    window.tab_widget.setCurrentWidget(second_runtime.page)
    app.processEvents()
    first_session = window.workspace.get_project_session(
        tab_id=first.tab_id, session_id=first.session_id
    )
    second_session = window.workspace.get_project_session(
        tab_id=second.tab_id, session_id=second.session_id
    )
    before_first = first_session.observe()
    before_second = second_session.observe()
    refreshed = []
    set_view_model = TimelineView.set_view_model

    def record_refresh(view, view_model):
        refreshed.append(view)
        return set_view_model(view, view_model)

    monkeypatch.setattr(TimelineView, "set_view_model", record_refresh)
    result = window._dispatch_edit_invocation(captured)
    app.processEvents()

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.command_rejection is not None
    assert result.command_rejection.code is WorkspaceCommandRejectionCode.TARGET_STALE
    after_first = first_session.observe()
    after_second = second_session.observe()
    assert after_first.state == before_first.state
    assert after_first.editing == before_first.editing
    assert create_project_semantic_snapshot(after_first.project) == create_project_semantic_snapshot(before_first.project)
    assert after_second.state == before_second.state
    assert after_second.editing == before_second.editing
    assert create_project_semantic_snapshot(after_second.project) == create_project_semantic_snapshot(before_second.project)
    assert window.workspace.observe().current_tab_id == second.tab_id
    assert refreshed == []
    window.save_current()
    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()
    window.save_current()
    _dispose_window(window, app)


def test_exit_qaction_uses_standard_quit_and_file_menu_reuses_instance() -> None:
    app = _app()
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMenu
    import movix.ui.qt as qt_module
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    action = window._actions["exit"]
    file_menu = window._window_chrome.file_menu

    assert action.shortcut() == QKeySequence(QKeySequence.StandardKey.Quit)
    assert sum(item is action for item in file_menu.actions()) == 1
    assert len(qt_module.__all__) == len(set(qt_module.__all__)) == 20
    assert "_WorkspaceExitDialog" not in qt_module.__all__
    assert not hasattr(qt_module, "_WorkspaceExitDialog")
    _dispose_window(window, app)


@pytest.mark.parametrize("entry", ("action", "close_event", "caption"))
def test_exit_entrypoints_share_one_application_router_dispatch(
    entry: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    dispatched = []
    dispatch = window._command_router.dispatch

    def record_dispatch(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    terminal_close_requests = []
    request_terminal_close = window._request_terminal_close_once

    def record_terminal_close_request():
        terminal_close_requests.append(True)
        return request_terminal_close()

    monkeypatch.setattr(
        window,
        "_request_terminal_close_once",
        record_terminal_close_request,
    )
    terminal_effects = []
    close_effect = window._effect_executor._close_callback

    def record_terminal_effect():
        terminal_effects.append(True)
        return close_effect()

    window._effect_executor._close_callback = record_terminal_effect
    window.show()
    app.processEvents()
    assert window.isVisible()
    if entry == "action":
        window._actions["exit"].trigger()
    elif entry == "close_event":
        window.close()
    else:
        window._window_chrome.titlebar.close_button.click()
    _wait_until(lambda: not window.isVisible())

    assert len(dispatched) == 1
    assert dispatched[0].command_id is CommandId.APPLICATION_EXIT
    assert dispatched[0].target is None
    assert window.workspace.observe().status.value == "closed"
    assert window.workspace.observe().tabs == ()
    assert window._page_host.currentWidget() is window._welcome_page
    assert terminal_effects == [True]
    assert terminal_close_requests == [True]
    assert not window.isVisible()
    _dispose_window(window, app)


def test_qt_application_exit_has_no_direct_owner_or_private_registry_path() -> None:
    from movix.ui.qt import product_shell
    from movix.ui.qt import _workspace_exit_driver

    source = inspect.getsource(product_shell)
    close_source = inspect.getsource(product_shell.WorkspaceWindow.closeEvent)
    request_source = inspect.getsource(product_shell.WorkspaceWindow.request_exit)
    resume_source = inspect.getsource(product_shell.WorkspaceWindow._run_exit_dialog)

    assert "._pending_exit" not in source
    assert "._exit_journal" not in source
    assert "._workspace.exit_workspace(" not in source
    assert "_close_index" not in close_source
    assert ".exit_workspace(" not in request_source
    assert ".continue_lifecycle(" not in resume_source
    assert "_command_router.dispatch" in request_source
    assert "_exit_driver.submit" in resume_source
    assert "router.continue_pending" in inspect.getsource(_workspace_exit_driver)


def test_exit_dialog_renders_public_dependency_and_task_dtos_and_builds_exact_plan(
    tmp_path: Path,
) -> None:
    """DTO consumption coverage; this does not claim real task runtime wiring."""
    app = _app()
    from movix.app import (
        ExitAggregateDecision,
        ExitLifecycleDependencyAction,
        ExitLifecycleDependencyObservation,
        ExitTabDecision,
        ExitTabObservation,
        ExitTaskAction,
        ExitTaskKind,
        ExitTaskObservation,
        ExitTaskPhase,
        ProjectSessionStatus,
        WorkspaceOperationKind,
    )
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt._workspace_exit_dialog import _WorkspaceExitDialog

    dependency = ExitLifecycleDependencyObservation(
        "save-operation-b",
        WorkspaceOperationKind.SAVE_PROJECT,
        ProjectSessionStatus.SAVING,
        "Saving B",
        "Wait for the existing Save to publish safely.",
        (ExitLifecycleDependencyAction.WAIT,),
    )
    wait_task = ExitTaskObservation(
        "export-a",
        ExitTaskKind.EXPORT,
        ExitTaskPhase.RUNNING,
        "Export A",
        "Encoding",
        (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        (
            (ExitTaskAction.WAIT, "Keep waiting for Export A."),
            (ExitTaskAction.CANCEL, "Request cooperative cancellation."),
        ),
    )
    explicit_task = ExitTaskObservation(
        "ai-c",
        ExitTaskKind.AI,
        ExitTaskPhase.CANDIDATE_READY,
        "AI candidate C",
        "Ready to apply",
        (ExitTaskAction.ABANDON,),
        ((ExitTaskAction.ABANDON, "Abandon the unapplied candidate."),),
    )

    def tab(
        name: str,
        *,
        dirty: bool,
        dependency=None,
        tasks=(),
    ):
        slug = name.lower()
        return ExitTabObservation(
            f"tab-{slug}",
            f"session-{slug}",
            1,
            2,
            f"runtime-{slug}",
            3,
            4,
            name,
            (tmp_path / f"{slug}.movix").resolve(),
            dirty,
            slug * 64 if len(slug) == 1 else "a" * 64,
            dependency is not None,
            ()
            if dependency is not None or not dirty
            else (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
            dependency,
            tasks,
        )

    decision = ExitAggregateDecision(
        "decision-exit",
        "operation-exit",
        "workspace-exit",
        (
            tab("A", dirty=True, tasks=(wait_task,)),
            tab("B", dirty=True, dependency=dependency),
            tab("C", dirty=False, tasks=(explicit_task,)),
        ),
    )
    dialog = _WorkspaceExitDialog(decision)
    dialog.show()
    app.processEvents()

    assert dialog.summary_tree.topLevelItemCount() == 3
    assert dialog.summary_tree.topLevelItem(0).text(0) == "A"
    assert dialog.summary_tree.topLevelItem(0).text(1) == "dirty"
    assert dialog.summary_tree.topLevelItem(1).child(0).text(3) == "Wait"
    assert "AI" in dialog.summary_tree.topLevelItem(2).child(0).text(0)
    assert not dialog._continue_button.isEnabled()
    assert (
        ExitTabDecision(dialog._tab_actions["tab-a"].currentData())
        is ExitTabDecision.SAVE
    )
    assert (
        ExitTaskAction(
            dialog._task_actions[("tab-a", "export-a")].currentData()
        )
        is ExitTaskAction.WAIT
    )
    first_editor = dialog._tab_actions["tab-a"]
    assert app.focusWidget() is first_editor
    QTest.keyClick(first_editor, Qt.Key.Key_End)
    QTest.keyClick(first_editor, Qt.Key.Key_Tab)
    assert app.focusWidget() is dialog._task_actions[("tab-a", "export-a")]
    dialog.set_tab_decision("tab-a", ExitTabDecision.DISCARD)
    dialog.set_task_action("tab-c", "ai-c", ExitTaskAction.ABANDON)
    assert dialog._continue_button.isEnabled()

    plan = dialog.build_plan()
    assert (plan.workspace_id, plan.operation_id, plan.decision_id) == (
        decision.workspace_id,
        decision.operation_id,
        decision.decision_id,
    )
    assert [(item.tab_id, item.decision) for item in plan.tab_items] == [
        ("tab-a", ExitTabDecision.DISCARD)
    ]
    assert [item.owner_operation_id for item in plan.lifecycle_items] == [
        "save-operation-b"
    ]
    assert [(item.task_observation_id, item.action) for item in plan.task_items] == [
        ("export-a", ExitTaskAction.WAIT),
        ("ai-c", ExitTaskAction.ABANDON),
    ]
    dialog.deleteLater()
    app.processEvents()


def test_aggregate_exit_return_keeps_all_tabs_dirty_and_restores_focus(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandId, WorkspaceStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    for name in ("a", "b", "c"):
        window.new_project((tmp_path / f"{name}.movix").resolve())
    a, b, c = window.workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_280)
    _dirty_tab(window, b.tab_id, width=1_024)
    window.show()
    window.tab_widget.setFocus()
    app.processEvents()
    records = []
    scripts = [{"accepted": False}]
    _install_scripted_exit_dialog(window, scripts, records)
    dispatched = []
    continued = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continued.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)

    window._actions["exit"].trigger()
    _wait_until(
        lambda: len(continued) == 1
        and window.workspace.observe().status is WorkspaceStatus.ACTIVE
        and not window._exit_driver.active
    )

    state = window.workspace.observe()
    assert len(records) == 1
    assert len(dispatched) == 1
    assert dispatched[0].command_id is CommandId.APPLICATION_EXIT
    assert dispatched[0].target is None
    assert len(continued) == 1 and continued[0][1].cancel
    assert [tab.tab_id for tab in records[0]["decision"].tabs] == [
        a.tab_id,
        b.tab_id,
        c.tab_id,
    ]
    assert state.status is WorkspaceStatus.ACTIVE
    assert [tab.is_dirty for tab in state.tabs] == [True, True, False]
    assert window.tab_widget.count() == 3
    assert window.isVisible()
    assert window._page_host.currentWidget() is window.tab_widget
    assert app.focusWidget() is not None
    assert app.focusWidget().window() is window
    _dispose_window(window, app)


def test_mixed_save_discard_uses_frozen_tabs_after_current_switch_and_closes_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import ExitTabDecision, WorkspaceStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    for name in ("a", "b", "c"):
        window.new_project((tmp_path / f"{name}.movix").resolve())
    a, b, c = window.workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_280)
    _dirty_tab(window, b.tab_id, width=1_024)
    b_before = b.path.read_bytes()
    records = []

    def configure(dialog):
        dialog.set_tab_decision(a.tab_id, ExitTabDecision.SAVE)
        dialog.set_tab_decision(b.tab_id, ExitTabDecision.DISCARD)
        window.tab_widget.setCurrentWidget(window._tabs_by_id[c.tab_id].page)
        app.processEvents()

    _install_scripted_exit_dialog(
        window,
        [{"accepted": True, "configure": configure}],
        records,
    )
    terminal_close_calls = []
    terminal_close = window._request_terminal_close_once

    def record_terminal_close():
        terminal_close_calls.append(True)
        return terminal_close()

    monkeypatch.setattr(window, "_request_terminal_close_once", record_terminal_close)
    dispatch_calls = []
    dispatch = window._command_router.dispatch

    def record_dispatch(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    window.show()
    window._actions["exit"].trigger()
    _wait_until(
        lambda: window.workspace.observe().status is WorkspaceStatus.CLOSED
        and not window._exit_driver.active
        and not window.isVisible()
    )

    assert len(dispatch_calls) == 2
    assert dispatch_calls[1].invocation_id == dispatch_calls[0].invocation_id
    assert len(records) == 1
    plan = records[0]["plan"]
    assert [(item.tab_id, item.decision) for item in plan.tab_items] == [
        (a.tab_id, ExitTabDecision.SAVE),
        (b.tab_id, ExitTabDecision.DISCARD),
    ]
    assert a.path.read_bytes() != b_before
    assert b.path.read_bytes() == b_before
    assert window.workspace.observe().status is WorkspaceStatus.CLOSED
    assert terminal_close_calls == [True]
    assert window._page_host.currentWidget() is window.tab_widget
    assert not window.isVisible()
    _dispose_window(window, app)


def test_exit_modal_reentrancy_does_not_dispatch_or_close_tabs_twice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import WorkspaceStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "dirty.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    records = []

    def reenter(_dialog):
        window._actions["exit"].trigger()
        window.close()

    _install_scripted_exit_dialog(
        window,
        [{"accepted": False, "configure": reenter}],
        records,
    )
    dispatch_calls = []
    dispatch = window._command_router.dispatch

    def record_dispatch(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    def close_tab_forbidden(*_args, **_kwargs):
        raise AssertionError("application Exit must not route through Close Tab")

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window, "_close_index", close_tab_forbidden)
    window.show()
    window._actions["exit"].trigger()
    _wait_until(
        lambda: window.workspace.observe().status is WorkspaceStatus.ACTIVE
        and not window._exit_driver.active
    )

    assert len(dispatch_calls) == 1
    assert len(records) == 1
    assert window.workspace.observe().status is WorkspaceStatus.ACTIVE
    assert window.workspace.observe().tabs[0].is_dirty
    assert window.isVisible()
    assert window._page_host.currentWidget() is window.tab_widget
    _dispose_window(window, app)


def test_lifecycle_qactions_dispatch_each_exact_command_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    paths = iter(
        (
            (tmp_path / "action-new.movix").resolve(),
            (tmp_path / "action-as.movix").resolve(),
        )
    )
    monkeypatch.setattr(window, "_choose_new_path", lambda: next(paths))
    monkeypatch.setattr(window, "_choose_save_path", lambda _title: next(paths))
    dispatched = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    window._actions["new"].trigger()
    created_tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, created_tab.tab_id, width=1_280)
    window._actions["save"].trigger()
    window._actions["save_as"].trigger()
    window._actions["close"].trigger()
    app.processEvents()

    assert [item.command_id for item in dispatched] == [
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_SAVE,
        CommandId.DOCUMENT_SAVE_AS,
        CommandId.DOCUMENT_CLOSE,
    ]
    assert dispatched[0].target is None
    assert all(item.target is not None for item in dispatched[1:])
    assert not window._lifecycle_driver.active
    _dispose_window(window, app)


def test_save_product_menu_and_shortcut_each_dispatch_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "entry-save.movix").resolve())
    dispatched = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    file_menu = window._window_chrome.file_menu
    menu_save = next(
        action for action in file_menu.actions() if action is window._actions["save"]
    )

    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    menu_save.trigger()
    assert len(dispatched) == 1
    _dirty_tab(window, tab.tab_id, width=1_024)
    menu_save.trigger()
    assert len(dispatched) == 2
    _dirty_tab(window, tab.tab_id, width=960)
    window.show()
    window.activateWindow()
    window.setFocus()
    app.processEvents()
    QTest.keyClick(
        window,
        Qt.Key.Key_S,
        Qt.KeyboardModifier.ControlModifier,
    )
    app.processEvents()

    assert len(dispatched) == 3
    assert all(item.command_id is CommandId.DOCUMENT_SAVE for item in dispatched)
    _dispose_window(window, app)


def test_save_as_chooser_and_result_remain_bound_to_origin_a_after_switch_to_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    _new_named_project(window, tmp_path / "origin-a.movix", "Origin A")
    _new_named_project(window, tmp_path / "current-b.movix", "Current B")
    a, b = window.workspace.observe().tabs
    preview_a = window._tabs_by_id[a.tab_id].preview_runtime
    preview_b = window._tabs_by_id[b.tab_id].preview_runtime
    _wait_until(lambda: preview_a.coordinator is not None)
    _wait_until(lambda: preview_b.coordinator is not None)
    preview_a_before = preview_a.observe_preview()
    preview_b_before = preview_b.observe_preview()
    window.tab_widget.setCurrentWidget(window._tabs_by_id[a.tab_id].page)
    app.processEvents()
    titles = []
    save_as_path = (tmp_path / "origin-a-copy.movix").resolve()

    def choose(title):
        titles.append(title)
        window.tab_widget.setCurrentWidget(window._tabs_by_id[b.tab_id].page)
        app.processEvents()
        return save_as_path

    monkeypatch.setattr(window, "_choose_save_path", choose)
    result = window.save_current_as()
    _wait_until(lambda: preview_a.coordinator is not None)

    assert result is not None and result.status.value == "committed"
    assert titles == ['Save "Origin A" As']
    state = window.workspace.observe()
    refreshed_a = next(tab for tab in state.tabs if tab.tab_id == a.tab_id)
    refreshed_b = next(tab for tab in state.tabs if tab.tab_id == b.tab_id)
    assert refreshed_a.path == save_as_path
    assert refreshed_b.path == b.path
    assert refreshed_a.display_name == "Origin A"
    assert refreshed_b.display_name == "Current B"
    project_a = window.workspace.get_project_session(
        tab_id=a.tab_id, session_id=a.session_id
    ).observe().project
    assert project_a.name == "Origin A"
    a_index = window.tab_widget.indexOf(window._tabs_by_id[a.tab_id].page)
    assert window.tab_widget.tabText(a_index) == "Origin A"
    assert window._tabs_by_id[a.tab_id].preview_runtime is preview_a
    assert window._tabs_by_id[b.tab_id].preview_runtime is preview_b
    assert preview_a.project_path == save_as_path
    assert preview_b.project_path == b.path
    assert preview_a.observe_preview() == preview_a_before
    assert preview_b.observe_preview() == preview_b_before
    assert state.current_tab_id == b.tab_id
    assert window._last_lifecycle_result.origin.target.tab_id == a.tab_id
    _dispose_window(window, app)


def test_save_as_preserves_core_issued_media_target_without_replacing_runtime(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor, Time, VideoStream
    from movix.ui.qt import WorkspaceWindow
    from tests.core.support import make_empty_project

    directory_a = tmp_path / "project-a"
    directory_b = tmp_path / "project-b"
    directory_a.mkdir()
    directory_b.mkdir()
    media_path = (directory_a / "camera.mp4").resolve()
    media_path.write_bytes(b"source")
    source = (directory_a / "relative.movix").resolve()
    target = (directory_b / "relative.movix").resolve()
    project = make_empty_project(name="Save As", project_id="save-as-project")
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str(media_path).replace("\\", "/"),
        ),
        streams=(VideoStream(id="video-1", duration=Time.seconds(1)),),
    )
    project.save_json(source)

    window = WorkspaceWindow()
    opened = window.open_project(source)
    assert opened is not None and opened.status.value == "committed"
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id].preview_runtime
    before = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    ).observe()
    before_target = before.project.get_asset("asset-1").semantic_media_target

    saved = window.save_current_as(target)

    assert saved is not None and saved.status.value == "committed"
    refreshed = window.workspace.observe().tabs[0]
    same_runtime = window._tabs_by_id[tab.tab_id].preview_runtime
    assert refreshed.path == target
    assert same_runtime is runtime
    assert runtime.project_path == target
    after = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    ).observe()
    assert after.project.get_asset("asset-1").semantic_media_target == before_target
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history == before.editing.history
    assert after.state.is_dirty == before.state.is_dirty
    assert not hasattr(runtime._video_decoder, "_project_directory")
    runtime.teardown_preview()
    _dispose_window(window, app)


def test_save_worker_keeps_qt_heartbeat_and_exact_a_origin_after_switch_to_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QTimer
    from movix.app import Workspace
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "worker-a.movix").resolve())
    window.new_project((tmp_path / "worker-b.movix").resolve())
    a, b = workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_401)
    window.tab_widget.setCurrentWidget(window._tabs_by_id[a.tab_id].page)
    app.processEvents()

    entered = threading.Event()
    release = threading.Event()
    worker_threads = []
    prepare = storage.prepare_publication

    def blocking_prepare(request):
        worker_threads.append(threading.get_ident())
        entered.set()
        assert release.wait(timeout=5)
        return prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    callback_threads = []
    callback = window._lifecycle_driver._result_callback

    def record_callback(job, result):
        callback_threads.append(threading.get_ident())
        callback(job, result)

    window._lifecycle_driver._result_callback = record_callback
    heartbeats = []

    def switch_and_release():
        heartbeats.append("tick")
        assert entered.is_set()
        window.tab_widget.setCurrentWidget(window._tabs_by_id[b.tab_id].page)
        release.set()

    QTimer.singleShot(30, switch_and_release)
    gui_thread = threading.get_ident()
    saved = window.save_current()

    assert saved is not None and saved.status.value == "committed"
    assert heartbeats == ["tick"]
    assert worker_threads and all(value != gui_thread for value in worker_threads)
    assert callback_threads == [gui_thread]
    assert window._last_lifecycle_result.origin.target.tab_id == a.tab_id
    state = workspace.observe()
    assert state.current_tab_id == b.tab_id
    assert not next(tab for tab in state.tabs if tab.tab_id == a.tab_id).is_dirty
    assert not window._lifecycle_driver.active
    _wait_until(
        lambda: not any(
            thread.name.startswith("movix-workspace-lifecycle")
            for thread in threading.enumerate()
        )
    )
    _dispose_window(window, app)


def test_noncurrent_tab_close_button_keeps_clicked_origin_after_current_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtWidgets import QMessageBox
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    _new_named_project(window, tmp_path / "close-a.movix", "Close Origin A")
    _new_named_project(window, tmp_path / "close-b.movix", "Close Current B")
    a, b = window.workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_402)
    window.tab_widget.setCurrentWidget(window._tabs_by_id[b.tab_id].page)
    app.processEvents()
    prompt = {}

    def choose_discard(_parent, title, text, _buttons, default_button):
        prompt.update(title=title, text=text, default=default_button)
        return QMessageBox.StandardButton.Discard

    monkeypatch.setattr(
        QMessageBox,
        "question",
        choose_discard,
    )
    dispatched = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    a_index = window.tab_widget.indexOf(window._tabs_by_id[a.tab_id].page)
    assert window._close_index(a_index)
    state = window.workspace.observe()
    assert dispatched == [dispatched[0]]
    assert dispatched[0].command_id is CommandId.DOCUMENT_CLOSE
    assert dispatched[0].target.tab_id == a.tab_id
    assert tuple(tab.tab_id for tab in state.tabs) == (b.tab_id,)
    assert state.current_tab_id == b.tab_id
    assert a.display_name in prompt["title"]
    assert a.display_name in prompt["text"]
    assert str(a.path) in prompt["text"]
    assert "save this project, then close it" in prompt["text"]
    assert "discard its unsaved changes, then close it" in prompt["text"]
    assert "keep this project open" in prompt["text"]
    assert prompt["default"] is QMessageBox.StandardButton.Save
    _dispose_window(window, app)


def test_active_task_close_names_origin_and_dialog_close_returns_to_editing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtWidgets import QMessageBox
    from movix.app import CloseTaskAction, CloseTaskDecision
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    _new_named_project(window, tmp_path / "task-origin-a.movix", "Task Origin A")
    _new_named_project(window, tmp_path / "task-current-b.movix", "Task Current B")
    a, b = window.workspace.observe().tabs
    window.tab_widget.setCurrentWidget(window._tabs_by_id[b.tab_id].page)
    app.processEvents()
    decision = CloseTaskDecision(
        "task-close-decision",
        "task-close-operation",
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.runtime_id,
        a.runtime_revision,
        a.runtime_generation,
        "task-observation",
        (CloseTaskAction.WAIT, CloseTaskAction.RETURN_TO_EDITING),
    )
    captured = {"buttons": []}
    add_button = QMessageBox.addButton

    def record_title(_box, title):
        captured["title"] = title

    def record_text(_box, text):
        captured["text"] = text

    def record_button(box, label, role):
        captured["buttons"].append(label)
        return add_button(box, label, role)

    monkeypatch.setattr(QMessageBox, "setWindowTitle", record_title)
    monkeypatch.setattr(QMessageBox, "setText", record_text)
    monkeypatch.setattr(QMessageBox, "addButton", record_button)
    monkeypatch.setattr(QMessageBox, "exec", lambda _box: 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda _box: None)

    action = window._choose_close_task_action(decision, a)

    assert action is CloseTaskAction.RETURN_TO_EDITING
    assert a.display_name in captured["title"]
    assert a.display_name in captured["text"]
    assert str(a.path) in captured["text"]
    assert "wait for the active task to finish" in captured["text"]
    assert "keep this project open" in captured["text"]
    assert captured["buttons"] == ["Wait", "Return to Editing"]
    assert "Cancel Task" not in captured["text"]
    assert window.workspace.observe().current_tab_id == b.tab_id
    _dispose_window(window, app)


def test_existing_save_terminal_delivers_fresh_exit_projection_to_qt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QTimer
    from movix.app import ExitTabDecision, Workspace, WorkspaceStatus
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "existing-save-a.movix").resolve())
    window.new_project((tmp_path / "existing-save-b.movix").resolve())
    a, b = workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_421)
    _dirty_tab(window, b.tab_id, width=1_422)
    window.tab_widget.setCurrentWidget(window._tabs_by_id[a.tab_id].page)
    app.processEvents()

    entered = threading.Event()
    release = threading.Event()
    prepare = storage.prepare_publication

    def blocking_a_prepare(request):
        if request.target == a.path:
            entered.set()
            assert release.wait(timeout=5)
        return prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_a_prepare)
    records = []

    def configure(dialog):
        dialog.set_tab_decision(b.tab_id, ExitTabDecision.DISCARD)

    _install_scripted_exit_dialog(
        window,
        [{"accepted": True, "configure": configure}],
        records,
    )
    lifecycle_results = []
    callback = window._lifecycle_driver._result_callback

    def record_lifecycle(job, result):
        lifecycle_results.append(result)
        callback(job, result)

    window._lifecycle_driver._result_callback = record_lifecycle

    def request_exit_after_save_admission():
        assert entered.is_set()
        window.request_exit()
        QTimer.singleShot(30, release.set)

    QTimer.singleShot(20, request_exit_after_save_admission)
    saved = window.save_current()
    _wait_until(
        lambda: workspace.observe().status is WorkspaceStatus.CLOSED
        and not window._exit_driver.active
    )

    assert saved is not None
    save_result = next(
        result
        for result in lifecycle_results
        if result.command_id.value == "document.save"
    )
    assert save_result.lifecycle_result is saved
    assert save_result.lifecycle_result.workspace_state.exit_delivery is not None
    assert save_result.lifecycle_result.workspace_state.exit_delivery.operation_id == (
        records[0]["decision"].operation_id
    )
    assert save_result.origin.target.tab_id == a.tab_id
    assert not save_result.lifecycle_result.workspace_state.tabs[0].is_dirty
    assert len(records) == 1
    _dispose_window(window, app)


def test_save_as_modal_reentrancy_does_not_dispatch_twice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "modal-origin.movix").resolve())
    dispatches = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    chooser_calls = 0

    def reentrant_chooser(_title):
        nonlocal chooser_calls
        chooser_calls += 1
        if chooser_calls == 1:
            window._actions["save_as"].trigger()
        return (tmp_path / "modal-target.movix").resolve()

    monkeypatch.setattr(window, "_choose_save_path", reentrant_chooser)
    result = window.save_current_as()

    assert result is not None
    assert chooser_calls == 1
    assert [item.command_id for item in dispatches] == [CommandId.DOCUMENT_SAVE_AS]
    _dispose_window(window, app)


def test_save_failure_and_save_as_conflict_preserve_exact_origin_state(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import CommandResultStatus, Workspace
    from movix.app.project_storage import _ProjectPublicationDisposition
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    _new_named_project(window, tmp_path / "failure-a.movix", "Failure A")
    _new_named_project(window, tmp_path / "failure-b.movix", "Failure B")
    a, b = workspace.observe().tabs
    preview_a = window._tabs_by_id[a.tab_id].preview_runtime
    preview_b = window._tabs_by_id[b.tab_id].preview_runtime
    _dirty_tab(window, a.tab_id, width=1_431)
    _wait_until(lambda: preview_a.coordinator is not None)
    _wait_until(lambda: preview_b.coordinator is not None)
    preview_observations = (
        preview_a.observe_preview(),
        preview_b.observe_preview(),
    )
    window.tab_widget.setCurrentWidget(window._tabs_by_id[a.tab_id].page)
    app.processEvents()
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)

    assert window.save_current() is None
    failed = window._last_lifecycle_result
    assert failed is not None and failed.status is CommandResultStatus.OWNER_ERROR
    after_failure = next(tab for tab in workspace.observe().tabs if tab.tab_id == a.tab_id)
    assert after_failure.is_dirty
    assert after_failure.path == a.path
    assert preview_a.project_path == a.path
    assert preview_b.project_path == b.path
    assert (preview_a.observe_preview(), preview_b.observe_preview()) == preview_observations
    failure_message = window.statusBar().currentMessage()
    assert a.display_name in failure_message
    assert str(a.path) in failure_message
    assert "remains open" in failure_message
    assert "still dirty" in failure_message
    assert "disk" not in failure_message.lower()

    assert window.save_current_as(b.path) is None
    conflicted = window._last_lifecycle_result
    assert conflicted is not None
    assert conflicted.status is CommandResultStatus.DIALOG_REQUIRED
    assert conflicted.operation_error is not None
    after_conflict = next(tab for tab in workspace.observe().tabs if tab.tab_id == a.tab_id)
    assert after_conflict.is_dirty
    assert after_conflict.path == a.path
    assert next(tab for tab in workspace.observe().tabs if tab.tab_id == b.tab_id).path == b.path
    assert preview_a.project_path == a.path
    assert preview_b.project_path == b.path
    assert (preview_a.observe_preview(), preview_b.observe_preview()) == preview_observations
    conflict_message = window.statusBar().currentMessage()
    assert a.display_name in conflict_message
    assert str(a.path) in conflict_message
    assert "remains open" in conflict_message
    assert "still dirty" in conflict_message
    _dispose_window(window, app)


def test_save_as_cancel_does_not_dispatch_or_change_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandResultStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "cancel-as.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    preview = window._tabs_by_id[tab.tab_id].preview_runtime
    preview_observation = preview.observe_preview()
    dispatches = []
    continuations = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continuations.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    monkeypatch.setattr(window, "_choose_save_path", lambda _title: None)
    assert window.save_current_as() is None
    assert len(dispatches) == 1
    assert len(continuations) == 1
    assert window._last_lifecycle_result is not None
    assert (
        window._last_lifecycle_result.status
        is CommandResultStatus.DIALOG_CANCELLED
    )
    assert window.workspace.observe().tabs[0].path == tab.path
    assert preview.project_path == tab.path
    assert preview.observe_preview() == preview_observation
    _dispose_window(window, app)


def test_partial_save_failure_reopens_replacement_and_never_resaves_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import Workspace, WorkspaceStatus
    from movix.app.project_storage import _ProjectPublicationDisposition
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "a.movix").resolve())
    window.new_project((tmp_path / "b.movix").resolve())
    a, b = workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_280)
    _dirty_tab(window, b.tab_id, width=1_024)
    storage.queue_outcome(_ProjectPublicationDisposition.PUBLISHED)
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    prepared = []
    prepare_publication = storage.prepare_publication

    def record_prepare(request):
        prepared.append(request.target)
        return prepare_publication(request)

    monkeypatch.setattr(storage, "prepare_publication", record_prepare)
    records = []
    _install_scripted_exit_dialog(
        window,
        [
            {"accepted": True},
            {"accepted": False},
        ],
        records,
    )
    dispatch_calls = []
    continue_calls = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continue_calls.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    window.show()
    window.tab_widget.setFocus()
    app.processEvents()
    window._actions["exit"].trigger()
    _wait_until(
        lambda: len(continue_calls) == 2
        and workspace.observe().status is WorkspaceStatus.ACTIVE
        and not window._exit_driver.active
    )

    state = workspace.observe()
    assert len(dispatch_calls) == 1
    assert len(continue_calls) == 2
    assert continue_calls[0][0].origin == continue_calls[1][0].origin
    assert continue_calls[0][0].token != continue_calls[1][0].token
    assert len(records) == 2
    assert records[1]["error_message"] == "The project could not be saved."
    assert [tab.is_dirty for tab in records[1]["decision"].tabs] == [False, True]
    assert prepared == [a.path, b.path]
    assert state.status is WorkspaceStatus.ACTIVE
    assert [tab.is_dirty for tab in state.tabs] == [False, True]
    assert [tab.tab_id for tab in state.tabs] == [a.tab_id, b.tab_id]
    assert window.isVisible()
    assert app.focusWidget() is not None
    assert app.focusWidget().window() is window
    _dispose_window(window, app)


def test_exit_plan_invalid_reuses_outer_for_correctable_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import ExitWorkspacePlan, WorkspaceStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "dirty.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)

    def invalid_plan(decision):
        return ExitWorkspacePlan(
            decision.workspace_id,
            decision.operation_id,
            decision.decision_id,
            (),
            (),
            (),
        )

    records = []
    _install_scripted_exit_dialog(
        window,
        [
            {"accepted": True, "plan": invalid_plan},
            {"accepted": False},
        ],
        records,
    )
    dispatch_calls = []
    continue_calls = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continue_calls.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    window.show()
    window._actions["exit"].trigger()
    _wait_until(
        lambda: len(continue_calls) == 2
        and window.workspace.observe().status is WorkspaceStatus.ACTIVE
        and not window._exit_driver.active
    )

    assert len(dispatch_calls) == 1
    assert len(continue_calls) == 2
    assert continue_calls[0][0] == continue_calls[1][0]
    assert len(records) == 2
    assert records[1]["error_message"]
    assert window.workspace.observe().status is WorkspaceStatus.ACTIVE
    assert window.workspace.observe().tabs[0].is_dirty
    assert window.isVisible()
    _dispose_window(window, app)


def test_wrong_exit_correlation_and_replay_have_no_owner_side_effect(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import (
        ContinueWorkspaceLifecycleRequest,
        WorkspaceContinuationRejectionCode,
        WorkspaceStatus,
    )
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "dirty.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    observed = {}
    records = []

    def reject_wrong_correlation(_dialog):
        state = window.workspace.observe()
        before = state.workspace_revision
        outer = window._exit_outer
        inner = state.exit_delivery.continuation
        assert outer is not None and inner is not None
        observed["outer"] = outer
        observed["inner"] = inner
        wrong = replace(inner, continuation_id="forged-exit-continuation")
        rejected = window._command_router.continue_pending(
            continuation=outer,
            payload=ContinueWorkspaceLifecycleRequest(wrong, cancel=True),
        )
        observed["wrong"] = rejected
        observed["revision"] = before
        assert window.workspace.observe().workspace_revision == before

    _install_scripted_exit_dialog(
        window,
        [{"accepted": False, "configure": reject_wrong_correlation}],
        records,
    )
    window.show()
    window._actions["exit"].trigger()
    app.processEvents()

    wrong = observed["wrong"]
    assert wrong.continuation_rejection is not None
    assert (
        wrong.continuation_rejection.code
        is WorkspaceContinuationRejectionCode.MISMATCH
    )
    assert window.workspace.observe().status is WorkspaceStatus.ACTIVE
    revision = window.workspace.observe().workspace_revision
    replay = window._command_router.continue_pending(
        continuation=observed["outer"],
        payload=ContinueWorkspaceLifecycleRequest(
            observed["inner"],
            cancel=True,
        ),
    )
    assert replay.continuation_rejection is not None
    assert window.workspace.observe().workspace_revision == revision
    assert window.workspace.observe().tabs[0].is_dirty
    assert window._page_host.currentWidget() is window.tab_widget
    _dispose_window(window, app)


def test_blocking_exit_publish_keeps_qt_responsive_and_routes_execution_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QTimer
    from movix.app import (
        CommandResultStatus,
        Workspace,
        WorkspaceLifecyclePendingKind,
        WorkspaceStatus,
    )
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "blocking-a.movix").resolve())
    window.new_project((tmp_path / "blocking-b.movix").resolve())
    first, second = workspace.observe().tabs
    _dirty_tab(window, first.tab_id, width=1_280)
    _dirty_tab(window, second.tab_id, width=1_024)

    publish_entered = threading.Event()
    release_publish = threading.Event()
    publications = []
    real_publish = storage.publish_prepared

    def blocking_publish(plan):
        publications.append(plan.target)
        publish_entered.set()
        assert release_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "publish_prepared", blocking_publish)
    records = []
    _install_scripted_exit_dialog(
        window,
        [
            {"accepted": True},
            {"accepted": False},
        ],
        records,
    )
    dispatches = []
    calls = []
    results = []
    worker_threads = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        calls.append((continuation, payload))
        worker_threads.append(threading.get_ident())
        result = continue_pending(continuation=continuation, payload=payload)
        results.append((payload, result))
        return result

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    gui_thread = threading.get_ident()
    callback_threads = []
    result_callback = window._exit_driver._result_callback

    def record_result_callback(kind, result):
        callback_threads.append(threading.get_ident())
        return result_callback(kind, result)

    window._exit_driver._result_callback = record_result_callback
    heartbeats = []
    heartbeat = QTimer(window)
    heartbeat.setInterval(5)
    heartbeat.timeout.connect(lambda: heartbeats.append(threading.get_ident()))
    heartbeat.start()
    window.show()

    try:
        window._actions["exit"].trigger()
        _wait_until(lambda: publish_entered.is_set())
        heartbeat_at_block = len(heartbeats)
        _wait_until(lambda: len(heartbeats) > heartbeat_at_block)
        _wait_until(
            lambda: len(results) >= 1
            and workspace.observe().exit_delivery is not None
            and workspace.observe().exit_delivery.continuation_claimed
        )
        assert window.isVisible()
        assert workspace.observe().status is not WorkspaceStatus.CLOSED
        assert heartbeats and all(item == gui_thread for item in heartbeats)
        assert len(records) == 2 and records[1]["return_only"]

        window._actions["exit"].trigger()
        window.close()
        _spin_qt_events(75)
        assert len(dispatches) == 1
        assert len(calls) == 2

        release_publish.set()
        _wait_until(
            lambda: workspace.observe().status is WorkspaceStatus.ACTIVE
            and not window._exit_driver.active
        )
    finally:
        release_publish.set()

    plan_result = next(result for request, result in results if request.exit_plan is not None)
    return_result = next(result for request, result in results if request.cancel)
    assert plan_result.status is CommandResultStatus.DIALOG_CANCELLED
    assert return_result.status is CommandResultStatus.PENDING
    assert return_result.lifecycle_result.pending_kind is (
        WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    )
    assert calls[0][0] == calls[1][0]
    assert all(item != gui_thread for item in worker_threads)
    assert callback_threads and all(item == gui_thread for item in callback_threads)
    assert [tab.is_dirty for tab in workspace.observe().tabs] == [False, True]
    assert publications == [first.path]
    assert window.isVisible()
    assert window._exit_driver._executor is None
    _wait_until(
        lambda: not any(
            thread.name.startswith("movix-workspace-exit") and thread.is_alive()
            for thread in threading.enumerate()
        )
    )
    heartbeat.stop()
    _dispose_window(window, app)


def test_keep_waiting_suppresses_repeat_until_user_requests_same_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import Workspace, WorkspaceStatus
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "waiting-a.movix").resolve())
    window.new_project((tmp_path / "waiting-b.movix").resolve())
    first, second = workspace.observe().tabs
    _dirty_tab(window, first.tab_id, width=1_280)
    _dirty_tab(window, second.tab_id, width=1_024)

    prepare_entered = threading.Event()
    release_prepare = threading.Event()
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        prepare_entered.set()
        assert release_prepare.wait(timeout=5)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    records = []
    _install_scripted_exit_dialog(
        window,
        [
            {"accepted": True},
            {"accepted": True},
            {"accepted": False},
        ],
        records,
    )
    dispatches = []
    continuations = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continuations.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    window.show()

    try:
        window._actions["exit"].trigger()
        _wait_until(lambda: prepare_entered.is_set() and len(records) == 2)
        assert records[1]["return_only"]
        _spin_qt_events(100)
        assert len(records) == 2
        assert len(continuations) == 1

        window.request_exit()
        _wait_until(
            lambda: len(records) == 3
            and workspace.observe().exit_delivery is not None
            and workspace.observe().exit_delivery.continuation_claimed
        )
        assert records[2]["return_only"]
        assert len(dispatches) == 1
        assert len(continuations) == 2
        assert continuations[0][0] == continuations[1][0]

        release_prepare.set()
        _wait_until(
            lambda: workspace.observe().status is WorkspaceStatus.ACTIVE
            and not window._exit_driver.active
        )
    finally:
        release_prepare.set()

    assert [tab.is_dirty for tab in workspace.observe().tabs] == [False, True]
    assert window.isVisible()
    _dispose_window(window, app)
