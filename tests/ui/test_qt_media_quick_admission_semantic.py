"""Quick import consumers stay usable while long full scans are blocked."""

from pathlib import Path
import shutil
from threading import Event

import pytest

pytest.importorskip("av")
pytest.importorskip("PySide6")

from movix.core import FrameRate, Time
from movix.media import (
    CadenceProbeMode,
    MediaLocationObservation,
    MediaUriKind,
    import_probed_asset,
    local_media_target,
    observe_media_target,
    probe_local_media,
)
from tests.core.support import make_empty_project
from tests.ui.test_qt_media_panel_composite_drop_semantic import _session
from tests.ui.test_qt_proxy_policy_semantic import (
    _open_workspace,
    _write_nonstandard_uhd_fixture,
)
from tests.ui.test_qt_workspace_window import _dispose_window


def _quick_project(directory: Path, paths: tuple[Path, ...]) -> Path:
    project = make_empty_project(
        name="Quick import", project_id="quick-import", edit_rate=FrameRate(30)
    )
    for index, path in enumerate(paths):
        asset_id = f"asset-{index}"
        target = local_media_target(str(path.resolve()))
        probe = probe_local_media(path, cadence_probe_mode=CadenceProbeMode.NONE)
        observed = observe_media_target(
            asset_id, target,
            location=MediaLocationObservation(
                target.normalized_absolute_path, MediaUriKind.ABSOLUTE_LOCAL,
                target.resolved_location_key,
            ),
            cadence_probe_mode=CadenceProbeMode.NONE,
        )
        stream_ids = {
            stream.container_stream_index: f"{asset_id}-stream-{number}"
            for number, stream in enumerate(probe.streams)
        }
        import_probed_asset(
            project, probe, asset_id=asset_id, name=path.stem,
            semantic_media_target=target, stream_ids=stream_ids,
            confirmed_stream_ids=tuple(stream_ids.values()),
            expected_media_baseline=observed.revision_signature,
        )
    destination = directory / "quick-import.movix"
    project.save_json(destination)
    return destination


def _assert_consumers_while_scanning(
    qt_application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    paths: tuple[Path, ...],
) -> None:
    import movix.media.observation_owner as observation_module

    project_path = _quick_project(tmp_path, paths)
    scan_started = Event()
    release = Event()
    physical_observe = observation_module.observe_media_target

    def observe(*args, **kwargs):
        if kwargs["cadence_probe_mode"] is CadenceProbeMode.FULL_SCAN:
            scan_started.set()
            while not release.is_set() and not kwargs["cancel_event"].is_set():
                release.wait(0.01)
        return physical_observe(*args, **kwargs)

    def encoder(_plan, cancel):
        # Prove scheduling/admission independently of a potentially hours-long
        # whole-file encode. The real scheduler owns its pending lifecycle.
        while not release.is_set() and not cancel.is_set():
            release.wait(0.01)

    monkeypatch.setattr(observation_module, "observe_media_target", observe)
    window, driver = _open_workspace(
        qt_application, project_path, encoder=encoder
    )
    try:
        assert scan_started.wait(2)
        scheduler = window.workspace.proxy_generation_scheduler
        driver.wait_for(
            lambda: all(
                scheduler.status(f"asset-{index}").state.value
                in {"queued", "generating"}
                for index in range(len(paths))
            ),
            description="automatic proxies despite the full-scan backlog",
            timeout_ms=15_000,
        )
        media, timeline = driver.media_panel(), driver.timeline()
        for index in range(len(paths)):
            target = timeline.canvas_global_point(Time.zero())
            media.drag_asset_over(f"asset-{index}", (target,))
            assert timeline.placement_ghost().get("valid") is True
            media.release_asset_drag(target)
            driver.wait_for(
                lambda: len(_session(window).observe().project.timeline.clips)
                == index + 1,
                description="quick-imported media committed to Timeline",
                timeout_ms=15_000,
            )
        state = _session(window).observe()
        assert state.editing.history.entry_count == len(paths)
        assert all(
            asset.validation.state.value == "full_scan_pending"
            for asset in state.project.assets
        )
        assert not release.is_set()
    finally:
        # Close cancels each backend at its existing production boundary;
        # never release the test gates into a real long full scan or encode.
        _dispose_window(window, qt_application)
        window.workspace.media_observation_owner.close()
        window.workspace.proxy_generation_scheduler.close()
        release.set()


def test_quick_import_can_generate_proxies_and_drop_before_full_scan(
    qt_application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _write_nonstandard_uhd_fixture(tmp_path / "first.mp4")
    paths = (first, tmp_path / "second.mp4", tmp_path / "third.mp4")
    for path in paths[1:]:
        shutil.copyfile(first, path)
    _assert_consumers_while_scanning(
        qt_application, tmp_path, monkeypatch, paths
    )
