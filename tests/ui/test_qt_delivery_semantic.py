"""FC-08 delivery semantics through the real Workspace controls."""

from __future__ import annotations

import json
import threading
import time
from fractions import Fraction
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    __import__("importlib").util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
)
from movix.export import (
    DeliveryPresetStore,
    DeliverySummaryStore,
    DeliveryTargetKind,
    DeliveryTaskOwner,
    DeliveryTaskState,
    ExportBackendError,
    ExportBackendErrorCode,
    ExportPhase,
    ExportStatus,
    FakeExportBackend,
    observe_local_file,
)
from movix.media import AssetObservedMedia, ObservedVideoStreamColor
from movix.export import ExportBackendError, ExportBackendErrorCode, ExportPhase
from movix.ui.qt import WorkspaceWindow
from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

from tests.media.support import color_facts
from tests.ui.support.semantic import ExportDriver
from movix.app import ExitTaskAction
from tests.ui.test_qt_workspace_window import (
    _media_ready_video_compiled_path,
    _ten_second_expected_media_baseline,
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _wait_until(predicate, *, timeout_ms: int = 8_000) -> None:
    app = _app()
    deadline = time.monotonic() + timeout_ms / 1_000
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for delivery state")
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()


def _observe_media(asset_id, _target, *, location, **_kwargs):
    baseline = _ten_second_expected_media_baseline()
    video_color = tuple(
        ObservedVideoStreamColor(
            stream.container_stream_index,
            stream.format_stream_id,
            color_facts(
                size_bytes=baseline.size_bytes,
                modified_time_ns=baseline.modified_time_ns,
            ),
        )
        for stream in baseline.physical_streams
        if stream.kind is StreamKind.VIDEO
    )
    return AssetObservedMedia(asset_id, location, baseline, video_color)


@pytest.fixture
def delivery_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import movix.media.observation_owner as observation_owner

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        _observe_media,
    )
    app = _app()
    window = WorkspaceWindow(
        _delivery_owner=DeliveryTaskOwner(
            summary_store=DeliverySummaryStore(
                tmp_path / "summaries.json"
            )
        ),
        _delivery_preset_store=DeliveryPresetStore(
            tmp_path / "presets.json"
        ),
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
    yield window, backends, app
    from tests.ui.test_qt_workspace_window import _dispose_window

    window._delivery_queue_timer.stop()
    window._delivery_owner.clear_terminal_tasks()
    for task in window._delivery_owner.tasks():
        window._delivery_owner.mark_stale(task.task_id, "test_teardown")
    _dispose_window(window, app)


def _open_project(window: WorkspaceWindow, tmp_path: Path, name: str) -> str:
    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    path = _media_ready_video_compiled_path(
        tmp_path / f"{name}.movix",
        project_id=f"project-{name.lower()}",
        sequence_id=f"sequence-{name.lower()}",
        program_settings=settings,
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    return window.workspace.observe().tabs[-1].tab_id




def _open_caption_project(
    window: WorkspaceWindow,
    tmp_path: Path,
    name: str,
    *,
    font_family: str = "Segoe UI",
    start_frame: int = 5,
    end_frame: int = 20,
) -> str:
    """Open a media-ready project with one cue on an explicit main track."""

    from tests.core.support import load_project, save_project

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    path = _media_ready_video_compiled_path(
        tmp_path / f"{name}.movix",
        project_id=f"project-{name.lower()}",
        sequence_id=f"sequence-{name.lower()}",
        program_settings=settings,
    )
    project = load_project(path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="captions",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en"),
            CaptionStyle.default(font_family=font_family),
            (
                CaptionCue(
                    "cue-1",
                    "hello",
                    TimeRange(
                        Time.frames(start_frame, FrameRate(25)),
                        Time.frames(
                            end_frame - start_frame,
                            FrameRate(25),
                        ),
                    ),
                ),
            ),
        ),
    )
    editor.set_main_caption_track("captions")
    save_project(project, path)
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    return window.workspace.observe().tabs[-1].tab_id


def _delayed_sidecar(monkeypatch: pytest.MonkeyPatch, request):
    """Make the real SRT publication block until the test releases it."""

    import movix.ui.qt._workspace_export as workspace_export

    real = workspace_export._publish_caption_sidecar
    started = threading.Event()
    release = threading.Event()

    def delayed(plan, **kwargs):
        started.set()
        assert release.wait(timeout=20)
        return real(plan, **kwargs)

    monkeypatch.setattr(
        workspace_export,
        "_publish_caption_sidecar",
        delayed,
    )
    request.addfinalizer(release.set)
    return real, started, release


def _task_status(window: WorkspaceWindow, tab_id: str, task_id: str):
    runtime = window._tabs_by_id[tab_id].export_runtime
    return runtime.delivery_owner.task(task_id)

def _tab_dirty(window: WorkspaceWindow, tab_id: str) -> bool:
    return next(
        tab.is_dirty
        for tab in window.workspace.observe().tabs
        if tab.tab_id == tab_id
    )


def _driver(window: WorkspaceWindow) -> ExportDriver:
    app = _app()
    runtime = window._tabs_by_id[
        window.workspace.observe().current_tab_id
    ]
    return ExportDriver(runtime.page, application=app)


def _open_panel(window: WorkspaceWindow) -> None:
    window._open_export_panel()
    _app().processEvents()


def test_check_reports_the_frozen_draft_without_creating_a_task(
    delivery_window,
    tmp_path: Path,
) -> None:
    window, _backends, _app_instance = delivery_window
    _open_project(window, tmp_path, "delivery-check")
    _open_panel(window)
    driver = _driver(window)
    driver.set_delivery_range_explicit(10, 40)
    driver.click_check()
    summary = driver.summary_text()
    assert "Sequence In/Out: 10–40" in summary
    assert "dirty" in summary or "saved" in summary
    assert "1920×1080" in summary
    assert driver.blockers_text() == ""
    runtime = window._tabs_by_id[window.workspace.observe().current_tab_id]
    assert runtime.export_runtime.delivery_owner.tasks() == ()
    assert runtime.export_runtime.panel.video_target_path is None


def test_caption_delivery_without_a_main_track_is_blocked_before_start(
    delivery_window,
    tmp_path: Path,
) -> None:
    window, backends, _app_instance = delivery_window
    _open_project(window, tmp_path, "delivery-captions")
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(2)
    driver.click_check()
    blockers = driver.blockers_text()
    # The panel explains the refusal; the typed code stays out of the copy.
    assert "select a main Caption Track first" in blockers
    assert "delivery_caption_track_required" not in blockers
    runtime = window._tabs_by_id[window.workspace.observe().current_tab_id]
    assert runtime.export_runtime.delivery_owner.tasks() == ()
    assert backends[runtime.tab_id].requests == ()


def test_start_freezes_range_and_keeps_editing_other_tabs_isolated(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, backends, _app_instance = delivery_window
    tab_a = _open_project(window, tmp_path, "delivery-a")
    tab_b = _open_project(window, tmp_path, "delivery-b")
    target = (tmp_path / "frozen-range.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_a].page)
    _open_panel(window)
    driver = _driver(window)
    driver.set_delivery_range_explicit(10, 40)
    driver.click_check()
    assert driver.blockers_text() == ""
    driver.click_start()
    backend_a = backends[tab_a]
    job_id = backend_a.wait_until_running()
    request = backend_a.requests[0]
    assert request.job_id == job_id
    assert request.plan.video_frame_count == 30
    assert request.plan.program_start.value == 10

    runtime_a = window._tabs_by_id[tab_a]
    frozen_request = runtime_a.export_runtime.delivery_owner.task(
        job_id
    ).request
    session_a = runtime_a.export_runtime._session
    dirty_before = _tab_dirty(window, tab_a)

    # Edit another tab while the frozen task keeps rendering.
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b].page)
    runtime_b = window._tabs_by_id[tab_b]
    runtime_b.export_runtime.refresh_project(
        runtime_b.export_runtime._project,
        runtime_b.export_runtime.project_path,
        runtime_b.export_runtime._project_revision,
    )
    assert (
        runtime_a.export_runtime.delivery_owner.task(job_id).request
        is frozen_request
    )
    assert _tab_dirty(window, tab_a) is dirty_before

    window.tab_widget.setCurrentWidget(runtime_a.page)
    backend_a.complete(job_id)
    _wait_until(
        lambda: window._tabs_by_id[tab_a]
        .export_runtime.delivery_owner.task(job_id)
        .state
        is DeliveryTaskState.SUCCEEDED
    )
    task = runtime_a.export_runtime.delivery_owner.task(job_id)
    assert task.output_paths == (str(target),)
    assert task.request is frozen_request
    panel = runtime_a.export_panel
    assert panel.task_status_text.startswith("Succeeded")
    assert window._tabs_by_id[tab_a].export_runtime.delivery_owner.recent_summaries
    assert _tab_dirty(window, tab_a) is dirty_before
    # No target file exists because the fake backend never writes one.
    assert not target.exists()


def test_second_tab_queues_and_runs_after_the_first_terminal(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, backends, _app_instance = delivery_window
    tab_a = _open_project(window, tmp_path, "queue-a")
    tab_b = _open_project(window, tmp_path, "queue-b")
    targets = iter(
        [
            (tmp_path / "queue-a.mp4").resolve(),
            (tmp_path / "queue-b.mp4").resolve(),
        ]
    )
    monkeypatch.setattr(window, "_choose_export_path", lambda: next(targets))

    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_a].page)
    _open_panel(window)
    _driver(window).click_start()
    job_a = backends[tab_a].wait_until_running()

    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b].page)
    _open_panel(window)
    driver_b = _driver(window)
    driver_b.click_start()
    owner = window._tabs_by_id[tab_a].export_runtime.delivery_owner
    queued = owner.queued_tasks()
    assert len(queued) == 1
    assert queued[0].request.video_target_path.endswith("queue-b.mp4")
    _wait_until(
        lambda: queued[0].task_id in driver_b.queue_task_ids()
    )
    assert driver_b.task_status_text() == "Queued"
    assert backends[tab_b].requests == ()
    driver_b.toggle_queue_pause()
    assert owner.scheduling_paused is True
    driver_b.toggle_queue_pause()
    assert owner.scheduling_paused is False

    backends[tab_a].complete(job_a)
    _wait_until(lambda: bool(backends[tab_b].requests))
    job_b = backends[tab_b].wait_until_running()
    assert job_b == queued[0].task_id
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b].page)
    backends[tab_b].complete(job_b)
    _wait_until(
        lambda: owner.task(job_a).state is DeliveryTaskState.SUCCEEDED
        and owner.task(job_b).state is DeliveryTaskState.SUCCEEDED
    )
    assert [summary.task_id for summary in owner.recent_summaries][:2] == [
        job_b,
        job_a,
    ]


def test_a_delivery_holding_the_export_slot_is_not_projected_as_queued(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Taking the only active slot is a real preflight, not a queued wait."""

    window, backends, _app_instance = delivery_window
    tab_a = _open_project(window, tmp_path, "slot-a")
    tab_b = _open_project(window, tmp_path, "slot-b")
    targets = iter(
        [
            (tmp_path / "slot-a.mp4").resolve(),
            (tmp_path / "slot-b.mp4").resolve(),
        ]
    )
    monkeypatch.setattr(window, "_choose_export_path", lambda: next(targets))
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_a].page)
    _open_panel(window)
    _driver(window).click_start()
    job_a = backends[tab_a].wait_until_running()
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b].page)
    _open_panel(window)
    _driver(window).click_start()
    owner = window._tabs_by_id[tab_a].export_runtime.delivery_owner
    queued = owner.queued_tasks()
    assert len(queued) == 1

    observed: list[DeliveryTaskState] = []
    original = _WorkspaceExportRuntime._revalidate_frozen

    def recording(runtime, request, phase):
        task = runtime.delivery_owner.task(queued[0].task_id)
        observed.append(task.state)
        return original(runtime, request, phase)

    monkeypatch.setattr(
        _WorkspaceExportRuntime,
        "_revalidate_frozen",
        recording,
    )
    backends[tab_a].complete(job_a)
    _wait_until(lambda: bool(observed))
    assert observed[0] is DeliveryTaskState.PREFLIGHT
    assert owner.queued_tasks() == ()
    job_b = backends[tab_b].wait_until_running()
    assert job_b == queued[0].task_id
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b].page)
    backends[tab_b].complete(job_b)
    _wait_until(
        lambda: owner.task(job_a).state is DeliveryTaskState.SUCCEEDED
        and owner.task(job_b).state is DeliveryTaskState.SUCCEEDED
    )


def test_a_delivery_is_preparing_before_the_first_rendered_frame(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``PREPARING`` is a real, observable production stage.

    The backend is held where a real encoder resolves its plan and opens media
    and encoder resources; the delivery task must already report ``preparing``
    there, be visible in the panel, and only then move to rendering.
    """

    window, backends, _app_instance = delivery_window
    tab = _open_project(window, tmp_path, "preparing")
    backend = backends[tab]
    backend.hold_at_preflight()
    target = (tmp_path / "preparing.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    _open_panel(window)
    driver = _driver(window)
    driver.click_start()
    job_id = backend.wait_until_preflight()
    owner = window._tabs_by_id[tab].export_runtime.delivery_owner
    _wait_until(
        lambda: owner.task(job_id) is not None
        and owner.task(job_id).state is DeliveryTaskState.PREPARING
    )
    task = owner.task(job_id)
    assert owner.queued_tasks() == ()
    assert task.phases == (
        DeliveryTaskState.QUEUED.value,
        DeliveryTaskState.PREFLIGHT.value,
        DeliveryTaskState.PREPARING.value,
    )
    driver.wait_for(
        lambda: driver.task_status_text().startswith("Preparing"),
        description="the panel shows the preparing stage",
        observe=driver.task_status_text,
    )
    assert backend.requests[-1].job_id == job_id
    backend.release_preflight(job_id)
    _wait_until(
        lambda: owner.task(job_id).state is DeliveryTaskState.RUNNING
    )
    assert owner.task(job_id).phases[-1] == DeliveryTaskState.RUNNING.value
    backend.complete(job_id)
    _wait_until(lambda: owner.task(job_id).state.is_terminal)
    assert owner.task(job_id).state is DeliveryTaskState.SUCCEEDED


def test_failed_delivery_is_retryable_from_the_queue(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, backends, _app_instance = delivery_window
    tab = _open_project(window, tmp_path, "retry-a")
    target = (tmp_path / "retry.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    _open_panel(window)
    driver = _driver(window)
    driver.click_start()
    backend = backends[tab]
    job_id = backend.wait_until_running()
    backend.fail(
        job_id,
        ExportBackendError(
            ExportBackendErrorCode.MEDIA_OFFLINE,
            "RAW PROVIDER MESSAGE",
            ExportPhase.PREFLIGHT,
        ),
    )
    runtime = window._tabs_by_id[tab]
    _wait_until(
        lambda: runtime.export_runtime.delivery_owner.task(
            job_id
        ).state
        is DeliveryTaskState.FAILED
    )
    assert driver.task_status_text().startswith("Failed")
    task = runtime.export_runtime.delivery_owner.task(job_id)
    assert task.error_code == "media_offline"
    assert task.is_retryable

    driver.select_queue_row(0)
    driver.click_queue_retry()
    owner = runtime.export_runtime.delivery_owner
    retried = [item for item in owner.tasks() if item.task_id != job_id]
    assert retried
    new_task = retried[0]
    assert new_task.request.program is task.request.program
    assert new_task.request.video_target_path == task.request.video_target_path
    retried_job = backends[tab].wait_until_running()
    assert retried_job == new_task.task_id
    backends[tab].complete(retried_job)
    _wait_until(
        lambda: owner.task(retried_job).state
        is DeliveryTaskState.SUCCEEDED
    )


def test_quick_export_uses_the_frozen_pipeline_and_default_target(
    delivery_window,
    tmp_path: Path,
) -> None:
    window, backends, _app_instance = delivery_window
    tab = _open_project(window, tmp_path, "quick-a")
    _open_panel(window)
    driver = _driver(window)
    driver.click_quick_export()
    backend = backends[tab]
    job_id = backend.wait_until_running()
    request = backend.requests[0]
    assert Path(request.target_path).name.endswith("-delivery.mp4")
    assert request.plan.timeline_duration.to_fraction() > 0
    backend.complete(job_id)
    owner = window._tabs_by_id[tab].export_runtime.delivery_owner
    _wait_until(
        lambda: owner.task(job_id).state is DeliveryTaskState.SUCCEEDED
    )
    assert driver.queue_task_ids() == (job_id,)


def test_saved_report_and_recent_summary_clear_are_independent(
    delivery_window,
    tmp_path: Path,
) -> None:
    window, backends, _app_instance = delivery_window
    tab = _open_project(window, tmp_path, "report-a")
    target = (tmp_path / "report.mp4").resolve()
    window._choose_export_path = lambda: target
    _open_panel(window)
    driver = _driver(window)
    driver.click_start()
    backend = backends[tab]
    job_id = backend.wait_until_running()
    backend.complete(job_id)
    runtime = window._tabs_by_id[tab].export_runtime
    owner = runtime.delivery_owner
    _wait_until(
        lambda: owner.task(job_id).state is DeliveryTaskState.SUCCEEDED
    )
    report_path = tmp_path / "report.json"
    assert runtime.save_delivery_report(job_id, report_path) is None
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["task"]["task_id"] == job_id
    assert payload["delivery"]["settings"]["container"] == "mp4"
    assert payload["targets"][0]["path"] == str(target)

    assert len(owner.recent_summaries) == 1
    driver.click_clear_recent()
    _wait_until(lambda: owner.recent_summaries == ())
    stored = json.loads(
        (tmp_path / "summaries.json").read_text(encoding="utf-8")
    )
    assert stored["summaries"] == []
    assert report_path.exists()


def test_queued_task_removal_is_terminal_and_leaves_no_output(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, backends, _app_instance = delivery_window
    tab_a = _open_project(window, tmp_path, "remove-a")
    tab_b = _open_project(window, tmp_path, "remove-b")
    targets = iter(
        [
            (tmp_path / "remove-a.mp4").resolve(),
            (tmp_path / "remove-b.mp4").resolve(),
        ]
    )
    monkeypatch.setattr(window, "_choose_export_path", lambda: next(targets))
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_a].page)
    _open_panel(window)
    _driver(window).click_start()
    job_a = backends[tab_a].wait_until_running()

    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b].page)
    _open_panel(window)
    driver_b = _driver(window)
    driver_b.click_start()
    owner = window._tabs_by_id[tab_a].export_runtime.delivery_owner
    queued = owner.queued_tasks()[0]
    driver_b.select_queue_task(queued.task_id)
    driver_b.click_queue_remove()
    _wait_until(
        lambda: owner.task(queued.task_id).state
        is DeliveryTaskState.CANCELLED
    )
    removed = owner.task(queued.task_id)
    assert removed.targets[0].state.value == "not_attempted"
    assert not Path(queued.request.video_target_path).exists()
    backends[tab_a].complete(job_a)
    _wait_until(
        lambda: owner.task(job_a).state is DeliveryTaskState.SUCCEEDED
    )
    # The removed task never runs.
    assert all(
        request.job_id != queued.task_id
        for request in backends[tab_b].requests
    )
    _wait_until(lambda: len(owner.recent_summaries) == 2)
    states = {summary.task_id: summary.state for summary in owner.recent_summaries}
    assert states[queued.task_id] is DeliveryTaskState.CANCELLED


def test_preset_save_and_delete_use_the_real_controls(
    delivery_window,
    tmp_path: Path,
) -> None:
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QPushButton

    window, _backends, _app_instance = delivery_window
    _open_project(window, tmp_path, "preset-a")
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(0)
    driver.choose_captions(2)
    panel = window._tabs_by_id[
        window.workspace.observe().current_tab_id
    ].export_panel
    name_field = panel.findChild(QLineEdit, "movix-export-preset-name")
    assert name_field is not None
    name_field.setFocus()
    QTest.keyClicks(name_field, "My caption delivery")
    save = panel.findChild(QPushButton, "movix-export-preset-save")
    assert save is not None
    driver._click_widget(save, description="save preset")
    runtime = window._tabs_by_id[
        window.workspace.observe().current_tab_id
    ].export_runtime
    names = [preset.name for preset in runtime.preset_library.user_presets]
    assert names == ["My caption delivery"]
    assert any(
        preset.name == "My caption delivery"
        for preset in runtime.preset_library.presets
    )
    assert "My caption delivery" in driver.preset_names()
    assert panel._preset.currentText() == "My caption delivery"
    stored = json.loads(
        (tmp_path / "presets.json").read_text(encoding="utf-8")
    )
    assert stored["presets"][0]["name"] == "My caption delivery"

    driver.choose_preset(3)
    delete = panel.findChild(QPushButton, "movix-export-preset-delete")
    assert delete is not None
    driver._click_widget(delete, description="delete preset")
    assert runtime.preset_library.user_presets == ()
    assert "My caption delivery" not in driver.preset_names()
    # Restoring defaults never deletes a built-in preset.
    restore = panel.findChild(QPushButton, "movix-export-preset-restore")
    assert restore is not None
    driver._click_widget(restore, description="restore defaults")
    assert len(runtime.preset_library.builtins) == 3

def test_burn_in_font_failure_still_delivers_the_srt_sidecar(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EDL-REQ-094/SC-024 through the real Workspace delivery controls."""

    window, backends, _app_instance = delivery_window
    tab = _open_caption_project(
        window,
        tmp_path,
        "font-partial",
        font_family="Definitely Missing Caption Font XYZ",
    )
    target = (tmp_path / "font-partial.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(2)
    driver.choose_captions(3)
    driver.click_check()
    blockers = driver.blockers_text()
    assert "font or glyph coverage is not reliable" in blockers
    assert "export_caption_font_unavailable" not in blockers
    driver.click_start()
    runtime = window._tabs_by_id[tab].export_runtime
    _wait_until(
        lambda: bool(runtime.delivery_owner.tasks())
        and runtime.delivery_owner.task(
            runtime.current_delivery_task().task_id
        ).state.is_terminal
    )
    task = runtime.current_delivery_task()
    assert task is not None
    assert task.state is DeliveryTaskState.PARTIALLY_SUCCEEDED
    assert backends[tab].requests == ()
    video = next(
        target
        for target in task.targets
        if target.kind.value == "video"
    )
    sidecar = next(
        target
        for target in task.targets
        if target.kind.value == "caption_sidecar"
    )
    assert video.state.value == "failed"
    assert video.error_code == "export_caption_font_unavailable"
    assert sidecar.state.value == "published"
    assert not target.exists()
    srt = Path(sidecar.path)
    assert srt.is_file()
    text = srt.read_text(encoding="utf-8")
    assert "hello" in text
    assert "00:00:00,200 --> 00:00:00,800" in text
    assert driver.task_status_text().startswith("Partially succeeded")
    report = tmp_path / "font-partial-report.json"
    assert runtime.save_delivery_report(task.task_id, report) is None
    payload = json.loads(report.read_text(encoding="utf-8"))
    states = {
        item["kind"]: (item["state"], item["error_code"])
        for item in payload["targets"]
    }
    assert states["video"] == ("failed", "export_caption_font_unavailable")
    assert states["caption_sidecar"] == ("published", None)
    assert payload["task"]["state"] == "partially_succeeded"


def test_redelivering_the_failed_sidecar_never_reruns_the_video(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EDL-REQ-095/SC-025 explicit partial recovery through the real panel."""

    import movix.ui.qt._workspace_export as workspace_export

    window, backends, _app_instance = delivery_window
    tab = _open_caption_project(window, tmp_path, "redeliver")
    target = (tmp_path / "redeliver.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    real = workspace_export._publish_caption_sidecar
    attempts = {"count": 0}

    def fail_once(plan, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise ExportBackendError(
                ExportBackendErrorCode.TARGET_INVALID,
                "sidecar target rejected",
                ExportPhase.PUBLISH,
                path=plan.target_path,
            )
        return real(plan, **kwargs)

    monkeypatch.setattr(
        workspace_export,
        "_publish_caption_sidecar",
        fail_once,
    )
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(2)
    driver.click_start()
    runtime = window._tabs_by_id[tab].export_runtime
    video_job = backends[tab].wait_until_running()
    backends[tab].complete(video_job)
    _wait_until(
        lambda: bool(runtime.delivery_owner.tasks())
        and runtime.delivery_owner.tasks()[0].state.is_terminal
    )
    first = runtime.delivery_owner.tasks()[0]
    assert first.state is DeliveryTaskState.PARTIALLY_SUCCEEDED
    sidecar = next(
        item
        for item in first.targets
        if item.kind.value == "caption_sidecar"
    )
    assert sidecar.state.value == "failed"
    assert attempts["count"] == 1
    assert len(backends[tab].requests) == 1

    driver.select_queue_task(first.task_id)
    assert driver.redeliver_failed_enabled() is True
    driver.click_redeliver_failed()
    _wait_until(
        lambda: len(runtime.delivery_owner.tasks()) == 2
    )
    new_task = next(
        item
        for item in runtime.delivery_owner.tasks()
        if item.task_id != first.task_id
    )
    assert new_task.request.target_kinds == (
        DeliveryTargetKind.CAPTION_SIDECAR,
    )
    assert new_task.request.request_id != first.request.request_id
    assert new_task.request.program is first.request.program
    assert new_task.request.plan is first.request.plan
    assert new_task.request.video_target_path is None
    assert new_task.request.expected_target_paths == (
        sidecar.path,
    )
    _wait_until(
        lambda: runtime.delivery_owner.task(
            new_task.task_id
        ).state.is_terminal
    )
    finished = runtime.delivery_owner.task(new_task.task_id)
    assert finished.state is DeliveryTaskState.SUCCEEDED
    assert Path(sidecar.path).is_file()
    # The successful video output was never part of the recovery request, so
    # no second video job could overwrite it.
    assert len(backends[tab].requests) == 1
    assert runtime.delivery_owner.task(
        first.task_id
    ).state is DeliveryTaskState.PARTIALLY_SUCCEEDED


def test_delayed_sidecar_keeps_close_and_exit_waiting_on_the_whole_task(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    request,
) -> None:
    """A publication in flight is a real task phase, not an early terminal."""

    window, backends, _app_instance = delivery_window
    tab = _open_caption_project(window, tmp_path, "delayed-close")
    _real, started, release = _delayed_sidecar(monkeypatch, request)
    target = (tmp_path / "delayed-close.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(2)
    driver.click_start()
    runtime = window._tabs_by_id[tab].export_runtime
    task_id = backends[tab].wait_until_running()
    backends[tab].complete(task_id)
    _wait_until(lambda: started.is_set())
    task = runtime.delivery_owner.task(task_id)
    assert task.state is DeliveryTaskState.RUNNING
    assert runtime.observe_export().active_job_id == task_id
    assert runtime.observe_export().cancel_available is True
    observation = runtime.observe_exit_task()
    assert observation is not None
    assert observation.kind is not None
    assert observation.allowed == (
        ExitTaskAction.WAIT,
        ExitTaskAction.CANCEL,
    )
    assert runtime._lease_id is not None
    with pytest.raises(RuntimeError):
        runtime.close()
    # The GUI thread is not blocked: other events still process.
    _app().processEvents()

    release.set()
    _wait_until(
        lambda: runtime.delivery_owner.task(task_id).state.is_terminal
    )
    finished = runtime.delivery_owner.task(task_id)
    assert finished.state is DeliveryTaskState.SUCCEEDED
    sidecar = next(
        item
        for item in finished.targets
        if item.kind.value == "caption_sidecar"
    )
    assert sidecar.state.value == "published"
    assert Path(sidecar.path).is_file()
    report = tmp_path / "delayed-close-report.json"
    assert runtime.save_delivery_report(task_id, report) is None
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["task"]["state"] == "succeeded"
    targets = {
        item["kind"]: item for item in payload["targets"]
    }
    assert targets["video"]["state"] == "published"
    assert targets["caption_sidecar"]["state"] == "published"
    assert targets["caption_sidecar"]["size_bytes"] == (
        Path(sidecar.path).stat().st_size
    )
    _wait_until(lambda: runtime._lease_id is None)
    runtime.close()
    assert runtime.is_closed


def test_cancel_while_the_sidecar_publishes_keeps_the_real_file(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    request,
) -> None:
    window, backends, _app_instance = delivery_window
    tab = _open_caption_project(window, tmp_path, "cancel-sidecar")
    _real, started, release = _delayed_sidecar(monkeypatch, request)
    target = (tmp_path / "cancel-sidecar.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(2)
    driver.click_start()
    runtime = window._tabs_by_id[tab].export_runtime
    task_id = backends[tab].wait_until_running()
    backends[tab].complete(task_id)
    _wait_until(lambda: started.is_set())
    _obs, cancelled_task, _error = runtime.cancel_export()
    assert cancelled_task == task_id
    task = runtime.delivery_owner.task(task_id)
    assert task.state is DeliveryTaskState.CANCELLING
    assert runtime.observe_export().cancel_available is False
    release.set()
    _wait_until(
        lambda: runtime.delivery_owner.task(task_id).state.is_terminal
    )
    finished = runtime.delivery_owner.task(task_id)
    sidecar = next(
        item
        for item in finished.targets
        if item.kind.value == "caption_sidecar"
    )
    # The publication had already reached the real target; the task never
    # claims that the file was revoked.
    assert sidecar.state.value == "published"
    assert Path(sidecar.path).is_file()
    assert finished.state is DeliveryTaskState.SUCCEEDED
    assert finished.output_paths == (str(target), sidecar.path)
    _wait_until(lambda: runtime._lease_id is None)
    runtime.close()


def test_cross_tab_queue_waits_for_a_publishing_sidecar(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    request,
) -> None:
    window, backends, _app_instance = delivery_window
    tab_a = _open_caption_project(window, tmp_path, "queue-caption")
    tab_b = _open_project(window, tmp_path, "queue-plain")
    _real, started, release = _delayed_sidecar(monkeypatch, request)
    targets = iter(
        [
            (tmp_path / "queue-caption.mp4").resolve(),
            (tmp_path / "queue-plain.mp4").resolve(),
        ]
    )
    monkeypatch.setattr(window, "_choose_export_path", lambda: next(targets))
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_a].page)
    _open_panel(window)
    driver_a = _driver(window)
    driver_a.choose_purpose(2)
    driver_a.click_start()
    task_a = backends[tab_a].wait_until_running()
    backends[tab_a].complete(task_a)
    _wait_until(lambda: started.is_set())
    owner = window._tabs_by_id[tab_a].export_runtime.delivery_owner
    assert owner.task(task_a).state is DeliveryTaskState.RUNNING

    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b].page)
    _open_panel(window)
    _driver(window).click_start()
    queued = owner.queued_tasks()
    assert len(queued) == 1
    assert queued[0].request.video_target_path.endswith("queue-plain.mp4")
    assert backends[tab_b].requests == ()

    release.set()
    _wait_until(lambda: owner.task(task_a).state.is_terminal)
    _wait_until(lambda: bool(backends[tab_b].requests))
    job_b = backends[tab_b].wait_until_running()
    assert job_b == queued[0].task_id
    backends[tab_b].complete(job_b)
    _wait_until(
        lambda: owner.task(job_b).state is DeliveryTaskState.SUCCEEDED
    )
    assert owner.task(task_a).state is DeliveryTaskState.SUCCEEDED


def test_late_sidecar_outcome_after_terminal_is_ignored(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt._workspace_export import _SidecarOutcome

    window, backends, _app_instance = delivery_window
    tab = _open_caption_project(window, tmp_path, "late-sidecar")
    target = (tmp_path / "late-sidecar.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(2)
    driver.click_start()
    runtime = window._tabs_by_id[tab].export_runtime
    task_id = backends[tab].wait_until_running()
    backends[tab].complete(task_id)
    _wait_until(
        lambda: runtime.delivery_owner.task(task_id).state.is_terminal
    )
    before = runtime.delivery_owner.task(task_id)
    runtime._receive_sidecar(
        _SidecarOutcome(task_id, None, RuntimeError("late sidecar"))
    )
    assert runtime.delivery_owner.task(task_id) == before



def test_cancel_during_the_video_never_publishes_the_sidecar(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, backends, _app_instance = delivery_window
    tab = _open_caption_project(window, tmp_path, "cancel-video")
    target = (tmp_path / "cancel-video.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(2)
    driver.click_start()
    runtime = window._tabs_by_id[tab].export_runtime
    task_id = backends[tab].wait_until_running()
    _obs, cancelled_task, error = runtime.cancel_export()
    assert error is None
    assert cancelled_task == task_id
    _wait_until(
        lambda: runtime.delivery_owner.task(task_id).state.is_terminal
    )
    finished = runtime.delivery_owner.task(task_id)
    assert finished.state is DeliveryTaskState.CANCELLED
    states = {item.kind.value: item.state.value for item in finished.targets}
    assert states["video"] == "cancelled"
    assert states["caption_sidecar"] == "not_attempted"
    sidecar = next(
        item
        for item in finished.targets
        if item.kind.value == "caption_sidecar"
    )
    assert not Path(sidecar.path).exists()
    assert list(tmp_path.glob("*.tmp.srt")) == []
    report = tmp_path / "cancel-video-report.json"
    assert runtime.save_delivery_report(task_id, report) is None
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["task"]["state"] == "cancelled"
    assert payload["targets"][0]["state"] == "cancelled"
    assert payload["targets"][1]["state"] == "not_attempted"


def _control_caption_font(
    monkeypatch: pytest.MonkeyPatch,
    *,
    available: bool = False,
):
    """Replace only the font environment observation, never the Project."""

    from movix.media import caption_rendering

    state = {"available": available}

    def observe(font):
        return caption_rendering.CaptionFontObservation(
            family=font.family,
            weight=font.weight,
            italic=font.italic,
            available=state["available"],
            resolved_family=font.family if state["available"] else None,
            matched_weight=font.weight if state["available"] else 0,
            matched_italic=font.italic if state["available"] else False,
        )

    def missing(font, texts):
        del font, texts
        return ()

    monkeypatch.setattr(
        caption_rendering,
        "observe_caption_font",
        observe,
    )
    monkeypatch.setattr(
        caption_rendering,
        "caption_missing_glyphs",
        missing,
    )
    return state


def _start_blocked_burn_in_delivery(
    window,
    monkeypatch,
    tmp_path: Path,
    name: str,
):
    tab = _open_caption_project(window, tmp_path, name)
    target = (tmp_path / f"{name}.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    _open_panel(window)
    driver = _driver(window)
    driver.choose_purpose(2)
    driver.choose_captions(3)
    driver.click_start()
    runtime = window._tabs_by_id[tab].export_runtime
    _wait_until(
        lambda: bool(runtime.delivery_owner.tasks())
        and runtime.delivery_owner.tasks()[0].state.is_terminal
    )
    return tab, target, driver, runtime, runtime.delivery_owner.tasks()[0]


def test_redelivering_the_failed_video_uses_a_fresh_font_observation(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A recovered environment observation allows the frozen video recovery."""

    window, backends, _app_instance = delivery_window
    state = _control_caption_font(monkeypatch, available=False)
    tab, target, driver, runtime, first = _start_blocked_burn_in_delivery(
        window,
        monkeypatch,
        tmp_path,
        "font-recover",
    )
    assert first.state is DeliveryTaskState.PARTIALLY_SUCCEEDED
    assert backends[tab].requests == ()
    video = next(
        item for item in first.targets if item.kind.value == "video"
    )
    sidecar = next(
        item
        for item in first.targets
        if item.kind.value == "caption_sidecar"
    )
    assert video.state.value == "failed"
    assert video.error_code == "export_caption_font_unavailable"
    assert sidecar.state.value == "published"
    srt_path = Path(sidecar.path)
    srt_bytes = srt_path.read_bytes()
    original_report = tmp_path / "font-recover-original.json"
    assert runtime.save_delivery_report(first.task_id, original_report) is None
    original_payload = json.loads(original_report.read_text(encoding="utf-8"))
    assert original_payload["task"]["state"] == "partially_succeeded"
    original_video_fact = next(
        item
        for item in original_payload["targets"]
        if item["kind"] == "video"
    )
    assert original_video_fact["state"] == "failed"
    assert original_video_fact["error_code"] == "export_caption_font_unavailable"

    # Only the environment observation changes; the Project, caption style,
    # text, range, Program and target identity stay frozen.
    state["available"] = True
    driver.select_queue_task(first.task_id)
    assert driver.redeliver_failed_enabled() is True
    driver.click_redeliver_failed()
    _wait_until(lambda: len(runtime.delivery_owner.tasks()) == 2)
    recovered = next(
        item
        for item in runtime.delivery_owner.tasks()
        if item.task_id != first.task_id
    )
    assert recovered.request.target_kinds == (DeliveryTargetKind.VIDEO,)
    assert recovered.request.request_id != first.request.request_id
    assert recovered.request.program is first.request.program
    assert recovered.request.plan is first.request.plan
    assert recovered.request.settings == first.request.settings
    assert recovered.request.requested_range == first.request.requested_range
    assert recovered.request.caption_cues == first.request.caption_cues
    assert recovered.request.video_target_path == first.request.video_target_path
    assert recovered.request.sidecar_target_path is None

    job = backends[tab].wait_until_running()
    assert job == recovered.task_id
    target.write_bytes(b"recovered-video-bytes")
    backends[tab].complete(job)
    _wait_until(
        lambda: runtime.delivery_owner.task(
            recovered.task_id
        ).state.is_terminal
    )
    finished = runtime.delivery_owner.task(recovered.task_id)
    assert finished.state is DeliveryTaskState.SUCCEEDED
    assert finished.request is recovered.request
    assert [item.kind for item in finished.targets] == [
        DeliveryTargetKind.VIDEO
    ]
    assert finished.targets[0].state.value == "published"
    assert target.read_bytes() == b"recovered-video-bytes"

    # The already published SRT is byte-for-byte unchanged.
    assert srt_path.read_bytes() == srt_bytes
    # The original task and its saved report keep the historical failure.
    original = runtime.delivery_owner.task(first.task_id)
    assert original == first
    assert original.state is DeliveryTaskState.PARTIALLY_SUCCEEDED
    assert original.targets[0].state.value == "failed"
    assert (
        json.loads(original_report.read_text(encoding="utf-8"))
        == original_payload
    )
    recovered_report = tmp_path / "font-recover-recovered.json"
    assert (
        runtime.save_delivery_report(recovered.task_id, recovered_report)
        is None
    )
    recovered_payload = json.loads(
        recovered_report.read_text(encoding="utf-8")
    )
    assert recovered_payload["task"]["task_id"] == recovered.task_id
    assert recovered_payload["task"]["state"] == "succeeded"
    assert [item["kind"] for item in recovered_payload["targets"]] == ["video"]
    assert recovered_payload["targets"][0]["state"] == "published"


def test_redelivering_the_failed_video_still_rejects_a_missing_font(
    delivery_window,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, backends, _app_instance = delivery_window
    state = _control_caption_font(monkeypatch, available=False)
    tab, _target, driver, runtime, first = _start_blocked_burn_in_delivery(
        window,
        monkeypatch,
        tmp_path,
        "font-still-missing",
    )
    sidecar = next(
        item
        for item in first.targets
        if item.kind.value == "caption_sidecar"
    )
    srt_bytes = Path(sidecar.path).read_bytes()
    assert state["available"] is False

    driver.select_queue_task(first.task_id)
    assert driver.redeliver_failed_enabled() is True
    driver.click_redeliver_failed()
    _wait_until(lambda: len(runtime.delivery_owner.tasks()) == 2)
    recovered = next(
        item
        for item in runtime.delivery_owner.tasks()
        if item.task_id != first.task_id
    )
    _wait_until(
        lambda: runtime.delivery_owner.task(
            recovered.task_id
        ).state.is_terminal
    )
    finished = runtime.delivery_owner.task(recovered.task_id)
    assert finished.state is DeliveryTaskState.FAILED
    assert [item.kind for item in finished.targets] == [
        DeliveryTargetKind.VIDEO
    ]
    assert finished.targets[0].state.value == "failed"
    assert finished.targets[0].error_code == "export_caption_font_unavailable"
    assert backends[tab].requests == ()
    assert Path(sidecar.path).read_bytes() == srt_bytes
    assert runtime.delivery_owner.task(
        first.task_id
    ).state is DeliveryTaskState.PARTIALLY_SUCCEEDED


def test_unreadable_delivery_user_documents_do_not_block_the_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rejected bounded user document keeps the product entry usable."""

    import os

    from movix.export.delivery import DeliveryIssueCode
    from movix.export.delivery_tasks import (
        DELIVERY_SUMMARY_DOCUMENT_UNREADABLE,
    )

    local = tmp_path / "local-app-data"
    delivery = local / "Movix" / "delivery"
    delivery.mkdir(parents=True)
    presets_path = delivery / "delivery_presets.json"
    summaries_path = delivery / "delivery_summaries.json"
    presets_path.write_text("{not json", encoding="utf-8")
    summaries_path.write_text(
        '{"version": "movix.delivery_summary.v9", "summaries": []}',
        encoding="utf-8",
    )
    monkeypatch.setenv("LOCALAPPDATA", str(local))

    # Construction is the product entry: a rejected document must not raise.
    window = WorkspaceWindow()
    owner = window._delivery_owner
    assert owner.tasks() == ()
    assert owner.recent_summaries == ()
    assert window._delivery_owner.summary_store.unreadable_reason == (
        DELIVERY_SUMMARY_DOCUMENT_UNREADABLE
    )
    assert len(window._delivery_preset_library.user_presets) == 0
    assert len(window._delivery_preset_library.builtins) == 3
    assert window._delivery_preset_store.unreadable_reason == (
        DeliveryIssueCode.PRESET_DOCUMENT_UNREADABLE.value
    )
    # Rejecting the documents never rewrites or deletes the user's bytes.
    assert presets_path.read_text(encoding="utf-8") == "{not json"
    assert summaries_path.read_text(encoding="utf-8").startswith(
        '{"version": "movix.delivery_summary.v9"'
    )

    _open_project(window, tmp_path, "unreadable-documents")
    _open_panel(window)
    driver = _driver(window)
    assert driver.preset_names() == tuple(
        preset.name for preset in window._delivery_preset_library.builtins
    )
    assert driver.queue_task_ids() == ()
