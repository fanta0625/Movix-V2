"""Quick-imported long video keeps Source and Timeline usable."""

import json
from pathlib import Path
import shutil
from threading import Event

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("av")

from movix.core import Time
from movix.media import CadenceProbeMode
from tests.ui.test_qt_media_panel_composite_drop_semantic import _session
from tests.ui.test_qt_media_quick_admission_semantic import _quick_project
from tests.ui.test_qt_proxy_policy_semantic import _open_workspace
from tests.ui.test_qt_workspace_window import _dispose_window


def test_long_unknown_cadence_source_does_not_invent_frames_or_lose_clip(
    qt_application, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.observation_owner as observation_module

    source = Path(__file__).parents[1] / "fixtures/media/av_sync_preview.mp4"
    media_path = tmp_path / source.name
    shutil.copyfile(source, media_path)
    project_path = _quick_project(tmp_path, (media_path,))
    data = json.loads(project_path.read_text(encoding="utf-8"))
    video = data["assets"][0]["streams"][0]
    assert video["kind"] == "video"
    assert video["frame_rate"] is None
    # Model a long, pending video using real media for the initial frame.
    # A duration is not evidence of cadence or a reason to synthesize PTS.
    video["duration"] = {"value": 21_600, "timescale": 1}
    project_path.write_text(json.dumps(data), encoding="utf-8")

    release = Event()
    physical_observe = observation_module.observe_media_target

    def observe(*args, **kwargs):
        if kwargs["cadence_probe_mode"] is CadenceProbeMode.FULL_SCAN:
            while not release.is_set() and not kwargs["cancel_event"].is_set():
                release.wait(0.01)
        return physical_observe(*args, **kwargs)

    monkeypatch.setattr(observation_module, "observe_media_target", observe)
    window, driver = _open_workspace(qt_application, project_path)
    try:
        media, timeline = driver.media_panel(), driver.timeline()
        target = timeline.canvas_global_point(Time.zero())
        media.drag_asset_over("asset-0", (target,))
        assert timeline.placement_ghost().get("valid") is True
        media.release_asset_drag(target)
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.clips) == 1,
            description="A/V clip placed before full verification",
        )
        before = _session(window).observe()
        clip_id = before.project.timeline.clips[0].id
        media.double_click_asset("asset-0")
        runtime = window._current_runtime().source_runtime
        navigator = runtime._coordinator._navigator
        assert navigator.frame_count == 0
        assert not navigator.can_step
        driver.wait_for(
            lambda: runtime._adapter.current_frame is not None,
            description="real Source frame without a fabricated cadence",
        )
        assert driver.source_monitor().media_status() == "unverified"
        after = _session(window).observe()
        assert after.editing.version == before.editing.version
        assert (
            after.editing.history.entry_count
            == before.editing.history.entry_count
        )
        assert after.project.timeline.clips == before.project.timeline.clips
        driver.switch_monitor_segment("program")
        assert timeline.card_window_bounds(clip_id)[1] > 0
    finally:
        _dispose_window(window, qt_application)
        window.workspace.media_observation_owner.close()
        window.workspace.proxy_generation_scheduler.close()
        release.set()
