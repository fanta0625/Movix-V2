"""Formal Workspace delivery of provisional media without a whole-file scan.

The product loop under test: an imported ``FULL_SCAN_PENDING`` Asset whose
background verification never completes (the ``FULL_SCAN`` work is blocked)
still reaches the formal Export panel, passes Check and Start, and completes its
delivery task. Export admits it from the quick index and would prove the consumed
range at real PTS while rendering; it never asks for the whole-file cadence scan
that the background owner was denied.
"""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
    ),
    reason="PySide6 and PyAV are required for the Workspace export path",
)

from movix.export import (
    DeliveryPresetStore,
    DeliverySummaryStore,
    DeliveryTaskOwner,
    DeliveryTaskState,
    FakeExportBackend,
)
from movix.media import CadenceProbeMode
from movix.ui.qt import WorkspaceWindow
from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

from tests.ui.support.semantic import ExportDriver
from tests.ui.test_qt_media_validation_semantic import _provisional_project
from tests.ui.test_qt_workspace_window import _dispose_window

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "media"
_MEDIA = _FIXTURES / "export_bt709_multistream.mp4"


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _wait_until(predicate, *, timeout_ms: int = 20_000) -> None:
    app = _app()
    deadline = time.monotonic() + timeout_ms / 1_000
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for the delivery state")
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()


@pytest.fixture
def provisional_delivery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import movix.media.observation_owner as observation_owner
    import movix.ui.qt._workspace_media_validation as media_validation

    # The background full verification is denied for this tab: it is the
    # evidence Export must not need.
    monkeypatch.setattr(
        media_validation,
        "build_media_validation_work",
        lambda *_args, **_kwargs: (),
    )
    modes: list[CadenceProbeMode] = []
    real_observe = observation_owner.observe_media_target

    def observe(*args, **kwargs):
        mode = kwargs.get("cadence_probe_mode", CadenceProbeMode.NONE)
        modes.append(mode)
        assert mode is not CadenceProbeMode.FULL_SCAN, (
            "the formal Export path requested a whole-file cadence scan"
        )
        return real_observe(*args, **kwargs)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)

    app = _app()
    window = WorkspaceWindow(
        _delivery_owner=DeliveryTaskOwner(
            summary_store=DeliverySummaryStore(tmp_path / "summaries.json")
        ),
        _delivery_preset_store=DeliveryPresetStore(tmp_path / "presets.json"),
    )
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
    window.show()
    app.processEvents()
    project_path = _provisional_project(tmp_path, media=_MEDIA)
    opened = window.open_project(project_path)
    assert opened is not None and opened.status.value == "committed"
    tab_id = window.workspace.observe().tabs[-1].tab_id
    yield window, tab_id, backends, modes, app
    window._delivery_queue_timer.stop()
    window._delivery_owner.clear_terminal_tasks()
    for task in window._delivery_owner.tasks():
        window._delivery_owner.mark_stale(task.task_id, "test_teardown")
    _dispose_window(window, app)


def _open_panel(window: WorkspaceWindow) -> ExportDriver:
    window._open_export_panel()
    _app().processEvents()
    tab = window._tabs_by_id[window.workspace.observe().current_tab_id]
    return ExportDriver(tab.page, application=_app())


def test_pending_media_passes_formal_export_check_and_start(
    provisional_delivery,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, tab_id, backends, modes, _app_instance = provisional_delivery
    target = (Path(window._tabs_by_id[tab_id].export_runtime.project_path)
              .parent / "provisional-delivery.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)

    driver = _open_panel(window)
    driver.click_check()
    assert driver.blockers_text() == ""
    assert CadenceProbeMode.FULL_SCAN not in modes

    driver.click_start()
    backend = backends[tab_id]
    job_id = backend.wait_until_running()
    # Export's own admission evidence is the quick index, once.
    assert modes and set(modes) == {CadenceProbeMode.NONE}
    runtime = window._tabs_by_id[tab_id].export_runtime
    task = runtime.delivery_owner.task(job_id)
    assert task.state is DeliveryTaskState.RUNNING
    assert task.request.video_target_path == str(target)

    backend.complete(job_id)
    _wait_until(
        lambda: runtime.delivery_owner.task(job_id).state
        is DeliveryTaskState.SUCCEEDED
    )
    assert runtime.delivery_owner.task(job_id).published_targets
    assert CadenceProbeMode.FULL_SCAN not in modes


def test_pending_media_never_reports_a_validation_blocker(
    provisional_delivery,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, tab_id, _backends, _modes, _app_instance = provisional_delivery
    target = (Path(window._tabs_by_id[tab_id].export_runtime.project_path)
              .parent / "provisional-check.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)

    driver = _open_panel(window)
    driver.click_check()

    summary = driver.summary_text()
    blockers = driver.blockers_text()
    assert "verification is still running" not in blockers
    assert "media verification failed" not in blockers
    assert "verification is still running" not in summary
