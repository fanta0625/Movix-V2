from __future__ import annotations

import importlib.util

import pytest

from movix.export import (
    ExportCoordinator,
    ExportError,
    ExportPresetId,
    ExportState,
    ExportStatus,
    FakeExportBackend,
    LIBX264_REFERENCE_V1,
    STANDARD_H264_SDR_V1,
    SourceRevisionContext,
)

from tests.export.support import make_export_scenario


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def test_offscreen_path_preset_progress_cancel_retry_open_and_close(tmp_path) -> None:
    _ensure_app()
    from movix.ui.qt import ExportPanel, QtExportController

    scenario = make_export_scenario()
    backend = FakeExportBackend(auto_complete=False)
    coordinator = _coordinator(scenario, backend)
    panel = ExportPanel()
    opened: list[str] = []
    target = tmp_path / "chosen.mp4"
    controller = QtExportController(
        coordinator=coordinator,
        panel=panel,
        choose_target=lambda: str(target),
        target_exists=lambda path: False,
        open_target=lambda path: opened.append(path) is None or True,
        poll_interval_ms=5,
    )

    assert panel.selected_preset_id is None
    controller.choose_target()
    assert panel.target_path == str(target)
    panel.set_selected_preset(ExportPresetId.LANDSCAPE_1080P_V0_1)
    controller.start()
    job_id = backend.wait_until_running()
    controller.pump()
    assert panel.cancel_enabled
    assert not panel.start_enabled

    backend.emit_progress(
        job_id,
        completed_video_frames=25,
        completed_audio_frames=48_000,
    )
    controller.pump()
    assert panel.progress_value == 500
    assert "启动时的工程版本" in panel.status_text

    controller.cancel()
    coordinator.wait_for_terminal(timeout=2)
    controller.pump()
    assert panel.retry_enabled
    assert "目标未发布" in panel.status_text
    controller.retry()
    retry_id = backend.wait_until_running()
    assert retry_id != job_id
    backend.complete(retry_id)
    coordinator.wait_for_terminal(timeout=2)
    controller.pump()
    assert panel.progress_value == 1000
    assert panel.open_output_enabled
    controller.open_output()
    assert opened == [str(target)]

    controller.close()
    assert controller.is_closed
    assert not controller.timer_active
    assert coordinator.is_closed
    assert coordinator.retained_worker_count == 0
    assert backend.retained_job_count == 0
    panel.close()


def test_existing_target_requires_explicit_confirmation(tmp_path) -> None:
    _ensure_app()
    from movix.ui.qt import ExportPanel, QtExportController

    scenario = make_export_scenario()
    backend = FakeExportBackend(auto_complete=False)
    coordinator = _coordinator(scenario, backend)
    panel = ExportPanel()
    target = tmp_path / "existing.mp4"
    target.write_bytes(b"existing")
    answers = iter((False, True))
    confirmations: list[str] = []
    controller = QtExportController(
        coordinator=coordinator,
        panel=panel,
        target_exists=lambda path: True,
        confirm_replace=lambda path: confirmations.append(path) is None
        and next(answers),
    )
    panel.set_selected_preset(ExportPresetId.PORTRAIT_1080P_V0_1)
    panel.set_target_path(str(target))

    controller.start()
    assert backend.requests == ()
    assert target.read_bytes() == b"existing"
    assert "已取消覆盖" in panel.error_text

    controller.start()
    job_id = backend.wait_until_running()
    assert backend.requests[0].replace_existing
    assert backend.requests[0].plan.preset.id is ExportPresetId.PORTRAIT_1080P_V0_1
    assert confirmations == [str(target), str(target)]
    controller.cancel()
    coordinator.wait_for_terminal(timeout=2)
    assert target.read_bytes() == b"existing"
    controller.close()
    panel.close()


@pytest.mark.parametrize(
    ("code", "expected"),
    (
        ("media_offline", "恢复源媒体"),
        ("media_binding_missing", "物理流绑定"),
        ("media_changed_during_export", "停止修改或替换"),
        ("export_encoder_unavailable", "不会自动切换编码器"),
        ("export_output_validation_failed", "目标未发布"),
        ("export_atomic_publish_unsupported", "覆盖选择"),
    ),
)
def test_structured_error_recovery_mapping(code: str, expected: str) -> None:
    _ensure_app()
    from movix.ui.qt import ExportPanel

    panel = ExportPanel()
    panel.set_export_state(
        ExportState(
            job_id="job-error",
            status=ExportStatus.ERROR,
            progress=None,
            target_path="target.mp4",
            error=ExportError(
                code=code,
                message="injected",
                phase="preflight",
                retryable=True,
            ),
        )
    )

    assert code in panel.error_text
    assert expected in panel.recovery_text
    assert panel.retry_enabled
    panel.close()


def test_missing_preset_and_non_mp4_path_do_not_start_job(tmp_path) -> None:
    _ensure_app()
    from movix.ui.qt import ExportPanel, QtExportController

    scenario = make_export_scenario()
    backend = FakeExportBackend(auto_complete=False)
    coordinator = _coordinator(scenario, backend)
    panel = ExportPanel()
    controller = QtExportController(coordinator=coordinator, panel=panel)
    panel.set_target_path(str(tmp_path / "wrong.mov"))

    controller.start()
    assert "明确选择" in panel.error_text
    panel.set_selected_preset(ExportPresetId.LANDSCAPE_1080P_V0_1)
    controller.start()
    assert ".mp4" in panel.error_text
    assert backend.requests == ()
    controller.close()
    panel.close()


def _coordinator(scenario, backend: FakeExportBackend) -> ExportCoordinator:
    return ExportCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline_id,
        backend=backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(None),
    )


def _ensure_app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application
