from __future__ import annotations

import os
from dataclasses import FrozenInstanceError, dataclass, replace
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6 import __version__ as PYSIDE_VERSION
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

import movix.app as app
import movix.export as export
import movix.ui.qt as qt
import movix.ui.qt._product_export as product_export
from movix.app import CommandId, CommandResult, CommandResultStatus, CommandRouter
from movix.app._canvas_session import (
    _CanvasPreset,
    _CanvasSessionSnapshot,
    _CanvasSessionState,
)
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportCoordinator,
    ExportError,
    ExportPhase,
    ExportPresetId,
    ExportState,
    ExportStatus,
    FakeExportBackend,
    LIBX264_REFERENCE_V1,
    SourceRevisionContext,
    STANDARD_H264_SDR_V1,
)
from movix.ui.qt._product_export import _CommandExportAdapter
from movix.ui.qt.command_actions import _QtCommandActionRegistry
from movix.ui.qt.command_dispatch import _QtCommandDispatchBridge
from movix.ui.qt.export_panel import ExportPanel
from movix.ui.qt.product_export_panel import _QtProductExportPanelAdapter

from tests.export.support import make_export_scenario
from tests.ui import test_qt_command_result_driver as result_driver_support


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    return QApplication.instance() or QApplication([])


class _SteadyRouter(CommandRouter):
    def __init__(self, snapshot: app.CommandStateSnapshot) -> None:
        self.snapshot_value = snapshot
        self.snapshot_calls = 0
        self.invocations: list[app.CommandInvocation] = []

    def snapshot(self) -> app.CommandStateSnapshot:
        self.snapshot_calls += 1
        return self.snapshot_value

    def dispatch(self, invocation: app.CommandInvocation) -> CommandResult:
        self.invocations.append(invocation)
        return CommandResult(
            CommandResultStatus.EXECUTED,
            invocation.command_id,
            self.snapshot_value,
        )

    def continue_pending(self, invocation: app.CommandInvocation) -> CommandResult:
        raise AssertionError(f"unexpected continuation: {invocation!r}")


@dataclass
class _Stack:
    coordinator: ExportCoordinator
    backend: FakeExportBackend
    canvas: _CanvasSessionState
    command_adapter: _CommandExportAdapter
    panel: ExportPanel
    registry: _QtCommandActionRegistry
    router: _SteadyRouter
    bridge: _QtCommandDispatchBridge
    adapter: _QtProductExportPanelAdapter

    def close(self) -> None:
        self.adapter.close()
        self.bridge.close()
        self.registry.close()
        if not self.coordinator.is_closed:
            self.coordinator.close()
        self.panel.close()


def _make_stack(
    *,
    session_id: str = "product-session",
    selected: _CanvasPreset | None = None,
) -> _Stack:
    scenario = make_export_scenario()
    backend = FakeExportBackend(auto_complete=False)
    job_ids = iter(f"panel-job-{index}" for index in range(1, 20))
    coordinator = ExportCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline_id,
        backend=backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(None),
        job_id_factory=job_ids.__next__,
    )
    canvas = _CanvasSessionState()
    canvas.activate_ready_session(session_id=session_id)
    if selected is not None:
        canvas.select(session_id=session_id, preset=selected)
    command_adapter = _CommandExportAdapter(
        session_id=session_id,
        project_id=scenario.project.id,
        timeline_id=scenario.timeline_id,
        coordinator=coordinator,
        canvas_state=canvas,
    )
    panel = ExportPanel()
    registry = _QtCommandActionRegistry()
    router = _SteadyRouter(result_driver_support._snapshot(session_id=session_id))
    bridge = _QtCommandDispatchBridge(router=router, registry=registry)
    bridge.refresh()
    adapter = _QtProductExportPanelAdapter(
        session_id=session_id,
        project_id=scenario.project.id,
        timeline_id=scenario.timeline_id,
        command_adapter=command_adapter,
        canvas_state=canvas,
        panel=panel,
        registry=registry,
        bridge=bridge,
    )
    return _Stack(
        coordinator,
        backend,
        canvas,
        command_adapter,
        panel,
        registry,
        router,
        bridge,
        adapter,
    )


def _panel_projection(panel: ExportPanel) -> tuple[object, ...]:
    return (
        panel._preset.currentIndex(),
        panel.target_path,
        panel.status_text,
        panel.error_text,
        panel.recovery_text,
        panel.progress_value,
        panel._job_canvas.text(),
        panel._receipt.text(),
        tuple(
            (
                button.text(),
                button.isVisible(),
                button.isEnabled(),
                button.isCheckable(),
                button.isChecked(),
                button.toolTip(),
                button.statusTip(),
            )
            for button in panel._product_command_buttons()
        ),
    )


def _backend_error() -> ExportBackendError:
    return ExportBackendError(
        ExportBackendErrorCode.ENCODE_FAILED,
        "injected product failure",
        ExportPhase.RENDER,
    )


def test_real_pyside_is_loaded_and_adapter_has_no_timer(qt_app: QApplication) -> None:
    stack = _make_stack()
    try:
        assert PYSIDE_VERSION
        assert not isinstance(stack.adapter, QTimer)
        assert stack.panel.findChildren(QTimer) == []
        assert stack.panel._preset.currentIndex() == 0
        assert stack.canvas.observe(session_id="product-session") == _CanvasSessionSnapshot(
            "product-session",
            None,
        )
    finally:
        stack.close()


def test_constructor_identity_failure_is_atomic_and_legacy_relay_remains(
    qt_app: QApplication,
) -> None:
    stack = _make_stack()
    stack.adapter.close()
    stack.panel.set_selected_preset(ExportPresetId.PORTRAIT_1080P_V0_1)
    stack.panel.set_target_path("legacy.mp4")
    before = _panel_projection(stack.panel)
    relayed: list[str] = []
    stack.panel.start_requested.connect(lambda: relayed.append("legacy"))
    try:
        with pytest.raises(ValueError, match="project_id"):
            _QtProductExportPanelAdapter(
                session_id=stack.command_adapter.session_id,
                project_id="wrong-project",
                timeline_id=stack.command_adapter.timeline_id,
                command_adapter=stack.command_adapter,
                canvas_state=stack.canvas,
                panel=stack.panel,
                registry=stack.registry,
                bridge=stack.bridge,
            )
        assert _panel_projection(stack.panel) == before
        assert stack.panel._product_binding_token is None
        stack.panel._start.click()
        assert relayed == ["legacy"]
    finally:
        stack.bridge.close()
        stack.registry.close()
        stack.coordinator.close()
        stack.panel.close()


@pytest.mark.parametrize(
    ("field", "invalid", "message"),
    (
        ("command_adapter", object(), "command_adapter"),
        ("canvas_state", object(), "canvas_state"),
        ("panel", object(), "panel"),
        ("registry", object(), "registry"),
        ("bridge", object(), "bridge"),
    ),
)
def test_constructor_rejects_wrong_dependency_types_before_binding(
    field: str,
    invalid: object,
    message: str,
) -> None:
    stack = _make_stack()
    stack.adapter.close()
    arguments: dict[str, object] = {
        "session_id": stack.command_adapter.session_id,
        "project_id": stack.command_adapter.project_id,
        "timeline_id": stack.command_adapter.timeline_id,
        "command_adapter": stack.command_adapter,
        "canvas_state": stack.canvas,
        "panel": stack.panel,
        "registry": stack.registry,
        "bridge": stack.bridge,
    }
    arguments[field] = invalid
    before = _panel_projection(stack.panel)
    try:
        with pytest.raises(TypeError, match=message):
            _QtProductExportPanelAdapter(**arguments)  # type: ignore[arg-type]
        assert stack.panel._product_binding_token is None
        assert _panel_projection(stack.panel) == before
    finally:
        stack.bridge.close()
        stack.registry.close()
        stack.coordinator.close()
        stack.panel.close()


def test_panel_rejects_duplicate_or_parallel_binding_without_extra_connection() -> None:
    stack = _make_stack()
    before = _panel_projection(stack.panel)
    before_calls = len(stack.router.invocations)
    try:
        with pytest.raises(RuntimeError, match="already has"):
            _QtProductExportPanelAdapter(
                session_id=stack.command_adapter.session_id,
                project_id=stack.command_adapter.project_id,
                timeline_id=stack.command_adapter.timeline_id,
                command_adapter=stack.command_adapter,
                canvas_state=stack.canvas,
                panel=stack.panel,
                registry=stack.registry,
                bridge=stack.bridge,
            )
        assert _panel_projection(stack.panel) == before
        stack.panel._start.click()
        assert len(stack.router.invocations) == before_calls + 1
    finally:
        stack.close()


def test_canvas_owner_first_rows_placeholder_and_exact_refresh() -> None:
    stack = _make_stack()
    try:
        baseline = stack.router.snapshot_calls
        stack.adapter.select_canvas_row(0)
        assert stack.canvas.observe(session_id="product-session").selected_preset is None
        assert stack.panel._preset.currentIndex() == 0
        assert stack.router.snapshot_calls == baseline

        stack.adapter.select_canvas_row(1)
        assert (
            stack.canvas.observe(session_id="product-session").selected_preset
            is _CanvasPreset.LANDSCAPE
        )
        assert stack.panel._preset.currentIndex() == 1
        assert stack.router.snapshot_calls == baseline + 1

        stack.adapter.select_canvas_row(1)
        stack.adapter.select_canvas_row(2)
        assert (
            stack.canvas.observe(session_id="product-session").selected_preset
            is _CanvasPreset.PORTRAIT
        )
        assert stack.panel._preset.currentIndex() == 2
        assert stack.router.snapshot_calls == baseline + 3

        stack.adapter.select_canvas_row(0)
        assert (
            stack.canvas.observe(session_id="product-session").selected_preset
            is _CanvasPreset.PORTRAIT
        )
        assert stack.panel._preset.currentIndex() == 2
        assert stack.router.snapshot_calls == baseline + 3
    finally:
        stack.close()


def test_canvas_failures_restore_owner_without_second_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stack = _make_stack(selected=_CanvasPreset.LANDSCAPE)
    original_select = _CanvasSessionState.select
    calls = 0

    def unknown_select(self: _CanvasSessionState, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        raise LookupError("owner failed")

    try:
        with pytest.raises(ValueError, match="Canvas row"):
            stack.adapter.select_canvas_row(99)
        assert calls == 0
        assert stack.panel._preset.currentIndex() == 1

        with monkeypatch.context() as context:
            context.setattr(_CanvasSessionState, "select", unknown_select)
            with pytest.raises(LookupError, match="owner failed"):
                stack.adapter.select_canvas_row(2)
        assert calls == 1
        assert stack.panel._preset.currentIndex() == 1
        assert stack.router.invocations == []

        def violating_select(self: _CanvasSessionState, **kwargs: object) -> object:
            original_select(self, **kwargs)  # type: ignore[arg-type]
            return _CanvasSessionSnapshot("wrong-session", _CanvasPreset.PORTRAIT)

        with monkeypatch.context() as context:
            context.setattr(_CanvasSessionState, "select", violating_select)
            with pytest.raises(ValueError, match="stale session_id"):
                stack.adapter.select_canvas_row(2)
        assert (
            stack.canvas.observe(session_id="product-session").selected_preset
            is _CanvasPreset.PORTRAIT
        )
        assert stack.panel._preset.currentIndex() == 2

        stack.canvas.activate_ready_session(session_id="new-session")
        committed_row = stack.panel._preset.currentIndex()
        with pytest.raises(ValueError, match="missing or stale"):
            stack.adapter.select_canvas_row(1)
        assert stack.panel._preset.currentIndex() == committed_row
    finally:
        stack.close()


def test_refresh_failure_does_not_roll_back_committed_canvas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stack = _make_stack(selected=_CanvasPreset.LANDSCAPE)
    failure = RuntimeError("refresh failed")

    def failed_refresh(_self: _QtCommandDispatchBridge) -> object:
        raise failure

    try:
        with monkeypatch.context() as context:
            context.setattr(_QtCommandDispatchBridge, "refresh", failed_refresh)
            with pytest.raises(RuntimeError, match="refresh failed") as captured:
                stack.adapter.select_canvas_row(2)
        assert captured.value is failure
        assert (
            stack.canvas.observe(session_id="product-session").selected_preset
            is _CanvasPreset.PORTRAIT
        )
        assert stack.panel._preset.currentIndex() == 2
    finally:
        stack.close()


def test_buttons_reuse_exact_actions_mirror_every_field_and_never_emit_legacy() -> None:
    stack = _make_stack()
    legacy = {command: 0 for command in _BUTTON_SIGNALS}
    for command, signal_name in _BUTTON_SIGNALS.items():
        getattr(stack.panel, signal_name).connect(
            lambda command=command: legacy.__setitem__(command, legacy[command] + 1)
        )
    try:
        for index, (command_id, button) in enumerate(
            zip(_BUTTON_SIGNALS, stack.panel._product_command_buttons())
        ):
            action = stack.registry.action_for(command_id)
            action.setText(f"action-{index}")
            action.setIcon(QIcon())
            action.setVisible(True)
            action.setEnabled(True)
            action.setCheckable(True)
            action.setChecked(index % 2 == 0)
            action.setToolTip(f"tip-{index}")
            action.setStatusTip(f"status-{index}")
            assert button.text() == action.text()
            assert button.icon().cacheKey() == action.icon().cacheKey()
            assert button.isHidden() is (not action.isVisible())
            assert button.isEnabled() is action.isEnabled()
            assert button.isCheckable() is action.isCheckable()
            assert button.isChecked() is action.isChecked()
            assert button.toolTip() == action.toolTip()
            assert button.statusTip() == action.statusTip()
            button.click()

        assert [item.command_id for item in stack.router.invocations] == list(
            _BUTTON_SIGNALS
        )
        assert all(item.payload is None for item in stack.router.invocations)
        assert all(count == 0 for count in legacy.values())
    finally:
        stack.close()


_BUTTON_SIGNALS = {
    CommandId.EXPORT_START: "start_requested",
    CommandId.EXPORT_CANCEL: "cancel_requested",
    CommandId.EXPORT_RETRY: "retry_requested",
    CommandId.EXPORT_OPEN_OUTPUT: "open_output_requested",
}


def test_start_button_uses_existing_typed_target_and_overwrite_result_chain(
    tmp_path: Path,
    qt_app: QApplication,
) -> None:
    scenario = make_export_scenario()
    coordinator = ExportCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline_id,
        backend=FakeExportBackend(auto_complete=False),
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(None),
    )
    canvas = _CanvasSessionState()
    canvas.activate_ready_session(session_id="dialog-session")
    canvas.select(session_id="dialog-session", preset=_CanvasPreset.LANDSCAPE)
    command_adapter = _CommandExportAdapter(
        session_id="dialog-session",
        project_id=scenario.project.id,
        timeline_id=scenario.timeline_id,
        coordinator=coordinator,
        canvas_state=canvas,
    )
    snapshot = result_driver_support._snapshot(session_id="dialog-session")
    dialog = result_driver_support._dialog_result(
        snapshot,
        app.CommandDialogKind.EXPORT_TARGET,
        CommandId.EXPORT_START,
    )
    final = result_driver_support._executed(snapshot, CommandId.EXPORT_START)
    router = result_driver_support._RecordingRouter(
        snapshot=snapshot,
        results=(dialog, final),
    )
    registry = _QtCommandActionRegistry()
    bridge = _QtCommandDispatchBridge(router=router, registry=registry)
    bridge.refresh()
    panel = ExportPanel()
    adapter = _QtProductExportPanelAdapter(
        session_id="dialog-session",
        project_id=scenario.project.id,
        timeline_id=scenario.timeline_id,
        command_adapter=command_adapter,
        canvas_state=canvas,
        panel=panel,
        registry=registry,
        bridge=bridge,
    )
    modal_state = result_driver_support._modal_state()
    target = tmp_path / "existing.mp4"
    port = result_driver_support._FakeDialogPort(
        modal_state=modal_state,
        export_targets=(target,),
        export_replaces=(True,),
    )
    driver = result_driver_support._driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=result_driver_support._TargetExists(True),
    )
    try:
        panel._start.click()
        result_driver_support._pump(qt_app)
        assert [item.payload for item in router.invocations] == [
            None,
            app.ExportStartCommandPayload(target, True),
        ]
        assert [name for name, _ in port.calls] == [
            "choose_export_target",
            "confirm_export_replace",
        ]
    finally:
        driver.close()
        adapter.close()
        bridge.close()
        registry.close()
        coordinator.close()
        panel.close()


def test_task_projection_separates_current_and_frozen_canvas_and_receipt(
    tmp_path: Path,
) -> None:
    stack = _make_stack(selected=_CanvasPreset.LANDSCAPE)
    target = tmp_path / "frozen.mp4"
    try:
        assert stack.panel._target.isReadOnly()
        assert stack.panel._browse.isHidden()
        assert stack.command_adapter.start(target=target, replace_existing=False) is None
        job_id = stack.backend.wait_until_running()
        request = stack.coordinator.last_request
        assert request is not None
        stack.backend.emit_progress(
            job_id,
            completed_video_frames=request.plan.video_frame_count // 2,
            completed_audio_frames=request.plan.audio_frame_count // 2,
        )
        stack.adapter.refresh()
        assert stack.panel.target_path == str(target)
        assert stack.panel._job_canvas.text() == "横屏"
        assert stack.panel._preset.currentIndex() == 1
        assert stack.panel.progress_value > 0

        buttons_before = tuple(
            (button.isVisible(), button.isEnabled(), button.isChecked())
            for button in stack.panel._product_command_buttons()
        )
        stack.adapter.select_canvas_row(2)
        stack.adapter.refresh()
        assert stack.panel._preset.currentIndex() == 2
        assert stack.panel._job_canvas.text() == "横屏"
        assert stack.coordinator.last_request is request
        assert request.plan.preset.id is ExportPresetId.LANDSCAPE_1080P_V0_1
        assert tuple(
            (button.isVisible(), button.isEnabled(), button.isChecked())
            for button in stack.panel._product_command_buttons()
        ) == buttons_before

        stack.backend.fail(job_id, _backend_error())
        stack.coordinator.wait_for_terminal(timeout=2)
        stack.adapter.refresh()
        assert "injected product failure" in stack.panel.error_text
        assert stack.panel._job_canvas.text() == "横屏"

        assert stack.command_adapter.retry() is None
        retry_id = stack.backend.wait_until_running()
        retry_request = stack.coordinator.last_request
        assert retry_request is not None
        assert retry_request.plan is request.plan
        assert retry_request.plan.preset.id is ExportPresetId.LANDSCAPE_1080P_V0_1
        stack.adapter.refresh()
        assert stack.panel._job_canvas.text() == "横屏"

        stack.backend.complete(retry_id)
        stack.coordinator.wait_for_terminal(timeout=2)
        receipt = stack.coordinator.receipt
        assert receipt is not None
        stack.adapter.refresh()
        assert stack.panel._job_canvas.text() == "横屏"
        assert str(receipt.output_size_bytes) in stack.panel._receipt.text()
        assert "已验证输出" in stack.panel._receipt.text()
    finally:
        stack.close()


def test_product_observation_is_frozen_exact_and_uses_real_plan_preset(
    tmp_path: Path,
) -> None:
    stack = _make_stack(selected=_CanvasPreset.PORTRAIT)
    try:
        target = tmp_path / "observation.mp4"
        assert stack.command_adapter.start(target=target, replace_existing=True) is None
        stack.backend.wait_until_running()
        observation = stack.command_adapter._observe_product(
            session_id="product-session",
            project_id=stack.command_adapter.project_id,
            timeline_id=stack.command_adapter.timeline_id,
            canvas_state=stack.canvas,
        )
        assert observation.session_id == "product-session"
        assert observation.project_id == stack.command_adapter.project_id
        assert observation.timeline_id == stack.command_adapter.timeline_id
        assert observation.state is stack.coordinator.state
        assert observation.request is stack.coordinator.last_request
        assert observation.receipt is None
        assert observation.canvas.selected_preset is _CanvasPreset.PORTRAIT
        assert observation.job_canvas is _CanvasPreset.PORTRAIT
        assert observation.request.plan.preset.id is ExportPresetId.PORTRAIT_1080P_V0_1
        with pytest.raises(FrozenInstanceError):
            observation.job_canvas = None  # type: ignore[misc]
    finally:
        stack.close()


@pytest.mark.parametrize("mapping_kind", ("zero", "multiple"))
def test_invalid_reverse_mapping_fails_before_any_widget_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mapping_kind: str,
) -> None:
    stack = _make_stack(selected=_CanvasPreset.LANDSCAPE)
    try:
        assert stack.command_adapter.start(
            target=tmp_path / "mapping.mp4",
            replace_existing=False,
        ) is None
        stack.backend.wait_until_running()
        before = _panel_projection(stack.panel)
        mapping = (
            {_CanvasPreset.PORTRAIT: ExportPresetId.PORTRAIT_1080P_V0_1}
            if mapping_kind == "zero"
            else {
                _CanvasPreset.LANDSCAPE: ExportPresetId.LANDSCAPE_1080P_V0_1,
                _CanvasPreset.PORTRAIT: ExportPresetId.LANDSCAPE_1080P_V0_1,
            }
        )
        monkeypatch.setattr(product_export, "_CANVAS_EXPORT_PRESETS", mapping)
        with pytest.raises(ValueError, match="exactly one"):
            stack.adapter.refresh()
        assert _panel_projection(stack.panel) == before
    finally:
        stack.close()


def test_invalid_request_and_receipt_identity_are_atomic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stack = _make_stack(selected=_CanvasPreset.LANDSCAPE)
    try:
        target = tmp_path / "identity.mp4"
        assert stack.command_adapter.start(target=target, replace_existing=False) is None
        job_id = stack.backend.wait_until_running()
        request = stack.coordinator.last_request
        assert request is not None
        before = _panel_projection(stack.panel)
        with monkeypatch.context() as context:
            context.setattr(
                ExportCoordinator,
                "last_request",
                property(lambda _self: replace(request, target_path="other.mp4")),
            )
            with pytest.raises(ValueError, match="target"):
                stack.adapter.refresh()
        assert _panel_projection(stack.panel) == before

        stack.backend.complete(job_id)
        stack.coordinator.wait_for_terminal(timeout=2)
        stack.adapter.refresh()
        receipt = stack.coordinator.receipt
        assert receipt is not None
        before = _panel_projection(stack.panel)
        with monkeypatch.context() as context:
            context.setattr(
                ExportCoordinator,
                "receipt",
                property(lambda _self: replace(receipt, job_id="wrong-job")),
            )
            with pytest.raises(ValueError, match="job_id"):
                stack.adapter.refresh()
        assert _panel_projection(stack.panel) == before
    finally:
        stack.close()


@pytest.mark.parametrize("identity", ("project", "timeline"))
def test_invalid_request_project_or_timeline_is_atomic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    identity: str,
) -> None:
    stack = _make_stack(selected=_CanvasPreset.LANDSCAPE)
    try:
        target = tmp_path / "owner-identity.mp4"
        assert stack.command_adapter.start(target=target, replace_existing=False) is None
        stack.backend.wait_until_running()
        request = stack.coordinator.last_request
        assert request is not None
        replacement = (
            replace(request.plan, project_id="wrong-project")
            if identity == "project"
            else replace(request.plan, timeline_id="wrong-timeline")
        )
        before = _panel_projection(stack.panel)
        monkeypatch.setattr(
            ExportCoordinator,
            "last_request",
            property(lambda _self: replace(request, plan=replacement)),
        )
        with pytest.raises(ValueError, match=f"{identity}_id"):
            stack.adapter.refresh()
        assert _panel_projection(stack.panel) == before
    finally:
        stack.close()


def test_synchronous_preflight_error_and_closed_have_no_job_canvas() -> None:
    from movix.core import FrameRate, Project

    project = Project.create(name="Empty", project_id="empty-project")
    timeline = project.create_timeline(
        timeline_id="empty-timeline",
        name="Empty",
        edit_rate=FrameRate(25),
    )
    project.set_main_timeline(timeline.id)
    backend = FakeExportBackend(auto_complete=False)
    coordinator = ExportCoordinator(
        project=project,
        timeline_id=timeline.id,
        backend=backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(None),
    )
    canvas = _CanvasSessionState()
    canvas.activate_ready_session(session_id="empty-session")
    canvas.select(session_id="empty-session", preset=_CanvasPreset.LANDSCAPE)
    command_adapter = _CommandExportAdapter(
        session_id="empty-session",
        project_id=project.id,
        timeline_id=timeline.id,
        coordinator=coordinator,
        canvas_state=canvas,
    )
    panel = ExportPanel()
    registry = _QtCommandActionRegistry()
    router = _SteadyRouter(result_driver_support._snapshot(session_id="empty-session"))
    bridge = _QtCommandDispatchBridge(router=router, registry=registry)
    bridge.refresh()
    adapter = _QtProductExportPanelAdapter(
        session_id="empty-session",
        project_id=project.id,
        timeline_id=timeline.id,
        command_adapter=command_adapter,
        canvas_state=canvas,
        panel=panel,
        registry=registry,
        bridge=bridge,
    )
    try:
        error = command_adapter.start(
            target=Path.cwd() / "empty.mp4",
            replace_existing=False,
        )
        assert error is not None
        adapter.refresh()
        assert panel._job_canvas.text() == "—"
        assert panel.target_path.endswith("empty.mp4")
        coordinator.close()
        adapter.refresh()
        assert panel._job_canvas.text() == "—"
        assert panel.target_path == ""
    finally:
        adapter.close()
        bridge.close()
        registry.close()
        if not coordinator.is_closed:
            coordinator.close()
        panel.close()


def test_bound_public_writers_fail_fast_then_close_restores_legacy_seam(
    tmp_path: Path,
) -> None:
    stack = _make_stack(selected=_CanvasPreset.LANDSCAPE)
    legacy: list[str] = []
    stack.panel.start_requested.connect(lambda: legacy.append("start"))
    try:
        for writer in (
            lambda: stack.panel.set_export_state(stack.coordinator.state),
            lambda: stack.panel.set_selected_preset(None),
            lambda: stack.panel.set_target_path("blocked.mp4"),
            lambda: stack.panel.set_input_error("blocked"),
        ):
            with pytest.raises(RuntimeError, match="product mode"):
                writer()

        target = tmp_path / "active-close.mp4"
        assert stack.command_adapter.start(target=target, replace_existing=False) is None
        stack.backend.wait_until_running()
        stack.adapter.refresh()
        retained = _panel_projection(stack.panel)[:8]
        dispatch_count = len(stack.router.invocations)

        stack.adapter.close()
        stack.adapter.close()
        assert stack.coordinator.has_active_job
        assert not stack.coordinator.is_closed
        assert _panel_projection(stack.panel)[:8] == retained
        assert not stack.panel._browse.isHidden()
        assert tuple(
            button.text() for button in stack.panel._product_command_buttons()
        ) == ("开始导出", "取消", "重试", "用系统播放器打开")
        stack.registry.action_for(CommandId.EXPORT_START).setText("detached action")
        assert stack.panel._start.text() == "开始导出"
        canvas_before = stack.canvas.observe(session_id="product-session")
        stack.adapter._on_canvas_activated(2)
        assert stack.canvas.observe(session_id="product-session") == canvas_before
        with pytest.raises(RuntimeError, match="closed"):
            stack.adapter.refresh()
        with pytest.raises(RuntimeError, match="closed"):
            stack.adapter.select_canvas_row(2)

        stack.panel.set_target_path("legacy-restored.mp4")
        stack.panel.set_selected_preset(ExportPresetId.LANDSCAPE_1080P_V0_1)
        stack.panel._start.click()
        assert legacy == ["start"]
        assert len(stack.router.invocations) == dispatch_count
    finally:
        stack.bridge.close()
        stack.registry.close()
        stack.coordinator.close()
        stack.panel.close()


def test_close_restores_last_legacy_export_state_control_policy() -> None:
    stack = _make_stack()
    stack.adapter.close()
    legacy_state = ExportState(
        job_id="legacy-error",
        status=ExportStatus.ERROR,
        progress=None,
        target_path="legacy.mp4",
        error=ExportError(
            code="export_cancelled",
            message="legacy retry",
            phase="render",
            retryable=True,
        ),
    )
    stack.panel.set_export_state(legacy_state)
    replacement = _QtProductExportPanelAdapter(
        session_id=stack.command_adapter.session_id,
        project_id=stack.command_adapter.project_id,
        timeline_id=stack.command_adapter.timeline_id,
        command_adapter=stack.command_adapter,
        canvas_state=stack.canvas,
        panel=stack.panel,
        registry=stack.registry,
        bridge=stack.bridge,
    )
    stack.adapter = replacement
    try:
        replacement.close()
        assert stack.panel.export_state is legacy_state
        assert stack.panel.retry_enabled
        assert stack.panel.start_enabled
        assert not stack.panel.cancel_enabled
        assert not stack.panel.open_output_enabled
        assert stack.panel._preset.isEnabled()
        assert stack.panel._browse.isEnabled()
    finally:
        stack.bridge.close()
        stack.registry.close()
        stack.coordinator.close()
        stack.panel.close()


def test_panel_can_be_reused_for_new_session_and_old_adapter_isolated() -> None:
    stack = _make_stack(selected=_CanvasPreset.LANDSCAPE)
    scenario = make_export_scenario()
    new_backend = FakeExportBackend(auto_complete=False)
    new_coordinator = ExportCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline_id,
        backend=new_backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(None),
    )
    try:
        stack.command_adapter.start(target=Path.cwd() / "old.mp4", replace_existing=False)
        stack.backend.wait_until_running()
        stack.adapter.refresh()
        old_adapter = stack.adapter
        old_adapter.close()
        stack.coordinator.close()

        stack.canvas.activate_ready_session(session_id="new-session")
        new_command_adapter = _CommandExportAdapter(
            session_id="new-session",
            project_id=scenario.project.id,
            timeline_id=scenario.timeline_id,
            coordinator=new_coordinator,
            canvas_state=stack.canvas,
        )
        new_adapter = _QtProductExportPanelAdapter(
            session_id="new-session",
            project_id=scenario.project.id,
            timeline_id=scenario.timeline_id,
            command_adapter=new_command_adapter,
            canvas_state=stack.canvas,
            panel=stack.panel,
            registry=stack.registry,
            bridge=stack.bridge,
        )
        stack.adapter = new_adapter
        assert stack.panel._preset.currentIndex() == 0
        assert stack.panel.target_path == ""
        assert stack.panel.progress_value == 0
        assert stack.panel._job_canvas.text() == "—"
        assert stack.panel._receipt.text() == "—"
        with pytest.raises(RuntimeError, match="closed"):
            old_adapter.refresh()
        new_adapter.select_canvas_row(2)
        assert (
            stack.canvas.observe(session_id="new-session").selected_preset
            is _CanvasPreset.PORTRAIT
        )
    finally:
        stack.adapter.close()
        stack.bridge.close()
        stack.registry.close()
        if not new_coordinator.is_closed:
            new_coordinator.close()
        if not stack.coordinator.is_closed:
            stack.coordinator.close()
        stack.panel.close()


def test_three_package_public_exports_stay_exact_and_unique() -> None:
    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    assert len(export.__all__) == len(set(export.__all__)) == 91
    assert "_QtProductExportPanelAdapter" not in qt.__all__
    assert not hasattr(qt, "_QtProductExportPanelAdapter")
