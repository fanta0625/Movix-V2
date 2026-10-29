"""Real Workspace audition controls: success, lifecycle, exclusion, failure."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from threading import Thread
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6 and the native media module are required",
)

from movix.app.playback import AudioDeviceRunState  # noqa: E402
from movix.core import (  # noqa: E402
    AudioStream,
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
)
from tests.export.backend_support import MEDIA_ROOT  # noqa: E402
from tests.ui.support.media_audition_fakes import (  # noqa: E402
    FakeAuditionDecoder,
    FakeAuditionDevice,
)


def _project(tmp_path: Path, *, audio_duration: Time = Time.seconds(30)) -> Path:
    from tests.export.backend_support import make_backend_project

    project, _timeline = make_backend_project(
        audio_index=None,
        duration=Time.seconds(1),
    )
    project.add_asset(
        asset_id="asset-audio",
        name="Music",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str((MEDIA_ROOT / "export_bt709_multistream.mp4").resolve()).replace(
                "\\", "/"
            ),
        ),
        streams=(
            AudioStream(
                "stream-audio",
                audio_duration,
                48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("stream-audio",),
    )
    target = tmp_path / "audition.movix.json"
    project.save_json(str(target))
    return target


def _window(devices: list[FakeAuditionDevice], decoder: object):
    from movix.ui.qt import WorkspaceWindow

    return WorkspaceWindow(
        _media_audition_device_factory=lambda _parent: (
            devices.append(FakeAuditionDevice()) or devices[-1]
        ),
        _media_audition_decoder=decoder,
    )


def _open(window: Any, application: Any, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    return WorkspaceDriver(window, application=application)


def _session(window: Any, tab_id: str) -> Any:
    tab = next(
        tab for tab in window.workspace.observe().tabs if tab.tab_id == tab_id
    )
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _audition(driver: Any, window: Any) -> tuple[Any, Any]:
    from PySide6.QtWidgets import QSlider, QToolButton

    del driver
    page = window._tabs.currentWidget()
    button = page.findChild(QToolButton, "movix-media-panel-audition")
    slider = page.findChild(QSlider, "movix-media-panel-audition-position")
    if button is None or slider is None:
        raise AssertionError("the current tab has no audition controls")
    return button, slider


def _queue_device_error(device: FakeAuditionDevice) -> None:
    thread = Thread(
        target=lambda: device.state_changed.emit(AudioDeviceRunState.ERROR)
    )
    thread.start()
    thread.join()


def _current_tab_id(window: Any) -> str:
    return window.workspace.observe().current_tab_id


def _start_audition(driver: Any, window: Any, *, asset_id: str = "asset-audio"):
    media = driver.media_panel()
    media.select_asset(asset_id)
    button, _slider = _audition(driver, window)
    driver.wait_for(button.isEnabled, description="audition button enabled")
    driver._click_widget(button, description="audition button")
    driver.wait_for(button.isChecked, description="audition to start")
    runtime = window._tabs_by_id[_current_tab_id(window)].media_audition_runtime
    driver.wait_for(
        lambda: runtime.owner.status.state.value == "playing"
        and runtime.owner.status.target is not None,
        description="audition owner to be playing",
    )
    return runtime


def test_successful_start_progress_seek_and_stop(
    qt_application: object, tmp_path: Path
) -> None:
    devices: list[FakeAuditionDevice] = []
    decoder = FakeAuditionDecoder()
    window = _window(devices, decoder)
    try:
        driver = _open(window, qt_application, _project(tmp_path))
        runtime = _start_audition(driver, window)
        device = devices[-1]
        assert device.start_calls == [1]
        assert device.reset_calls == [(1, 0)]
        assert decoder.calls[0][0] == Time.zero()

        device.advance(10)
        device.state = AudioDeviceRunState.IDLE
        _button, slider = _audition(driver, window)
        driver.wait_for(
            lambda: slider.value() >= 300,
            description="audition progress from the device clock",
        )
        assert runtime.owner.status.position == Time.seconds(10)

        button, _slider = _audition(driver, window)
        driver.drag_slider("movix-media-panel-audition-position", fraction=0.5)
        driver.wait_for(
            lambda: len(devices) >= 2,
            description="seek to reopen the device at the new position",
        )
        assert len(devices[-1].reset_calls) == 1
        assert 0.48 <= runtime.projection().position_fraction <= 0.52
        assert devices[0].closed is True

        driver._click_widget(button, description="stop audition")
        driver.wait_for(
            lambda: runtime.owner.status.state.value == "idle",
            description="audition to stop",
        )
        assert devices[-1].closed is True
    finally:
        window.hide()
        window.deleteLater()


def test_selection_change_and_program_exclusion(
    qt_application: object, tmp_path: Path
) -> None:
    devices: list[FakeAuditionDevice] = []
    window = _window(devices, FakeAuditionDecoder())
    try:
        driver = _open(window, qt_application, _project(tmp_path))
        runtime = _start_audition(driver, window)
        driver.media_panel().select_asset("asset-selected")
        driver.wait_for(
            lambda: runtime.owner.status.state.value == "idle",
            description="a different selected target to revoke the audition",
        )
        assert devices[-1].closed is True

        runtime = _start_audition(driver, window)
        preview = driver.preview()
        preview.wait_for_transport()
        preview.click_play()
        preview.wait_for_playing(True)
        driver.wait_for(
            lambda: runtime.owner.status.state.value != "playing",
            description="Program playback to pause the audition",
        )

        runtime = _start_audition(driver, window)
        driver.wait_for(
            lambda: preview.is_playing() is False,
            description="the audition to pause Program playback",
        )
        button, _slider = _audition(driver, window)
        driver._click_widget(button, description="stop audition")
    finally:
        window.hide()
        window.deleteLater()


def test_tab_switch_and_close_release_the_audition(
    qt_application: object, tmp_path: Path
) -> None:
    devices: list[FakeAuditionDevice] = []
    window = _window(devices, FakeAuditionDecoder())
    try:
        path = _project(tmp_path)
        second = tmp_path / "audition_b.movix.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["id"] = "backend-project-b"
        document["sequence"]["id"] = "sequence-main-b"
        document["sequence"]["timeline_id"] = "timeline-main-b"
        document["timeline"]["id"] = "timeline-main-b"
        second.write_text(json.dumps(document), encoding="utf-8")
        driver = _open(window, qt_application, path)
        window.open_project(second)
        driver.process_events()
        driver.wait_for(
            lambda: len(window.workspace.observe().tabs) == 2,
            description="two project tabs",
        )
        driver.select_tab(0)
        first_tab = window.workspace.observe().current_tab_id
        runtime = _start_audition(driver, window)
        first_device = devices[-1]
        driver.select_tab(1)
        driver.wait_for(
            lambda: runtime.owner.status.state.value == "idle",
            description="switching tabs to revoke the audition",
        )
        assert runtime.owner.status.code == ""
        assert first_device.closed is True
        # A late signal from the revoked session must not publish a failure.
        _queue_device_error(first_device)
        driver.process_events()
        driver.process_events()
        assert runtime.owner.status.state.value == "idle"
        assert runtime.owner.status.code == ""

        driver.select_tab(0)
        runtime = _start_audition(driver, window)
        owner = runtime.owner
        driver.close_tab(0)
        driver.wait_for(
            lambda: first_tab not in window._tabs_by_id,
            description="the audition tab to close",
        )
        assert owner.is_closed is True
        assert owner.status.state.value == "idle"
        assert owner.status.code == ""
        assert devices[-1].closed is True
    finally:
        window.hide()
        window.deleteLater()


def test_revision_change_revokes_the_audition(
    qt_application: object, tmp_path: Path
) -> None:
    devices: list[FakeAuditionDevice] = []
    window = _window(devices, FakeAuditionDecoder())
    try:
        driver = _open(window, qt_application, _project(tmp_path))
        tab_id = _current_tab_id(window)
        runtime = _start_audition(driver, window)
        session = _session(window, tab_id)
        before = session.observe().editing.version.project_revision
        from movix.core import SequenceMarker
        from movix.editing import (
            AddSequenceMarkerEdit,
            ProjectEditRequest,
            ProjectEditStatus,
        )

        result = session.editing.execute(
            ProjectEditRequest(
                expected=session.observe().editing.version,
                operations=(
                    AddSequenceMarkerEdit(
                        SequenceMarker("marker-audition", Time.zero(), "Marker")
                    ),
                ),
                name="Add marker",
                impact_summary=("marker",),
            )
        )
        assert result.status is ProjectEditStatus.COMMITTED, result
        window._sync_from_workspace()
        driver.wait_for(
            lambda: _session(window, tab_id).observe().editing.version.project_revision
            > before,
            description="a Project revision change",
        )
        driver.wait_for(
            lambda: runtime.owner.status.state.value == "idle",
            description="the revision change to revoke the audition",
        )
        assert devices[-1].closed is True
    finally:
        window.hide()
        window.deleteLater()


def test_late_chunk_failure_is_typed_and_not_revived(
    qt_application: object, tmp_path: Path
) -> None:
    devices: list[FakeAuditionDevice] = []
    decoder = FakeAuditionDecoder(fail_on_call=2)
    window = _window(devices, decoder)
    try:
        driver = _open(
            window,
            qt_application,
            _project(tmp_path, audio_duration=Time.seconds(35)),
        )
        tab_id = _current_tab_id(window)
        runtime = _start_audition(driver, window)
        device = devices[-1]
        device.advance(10)
        device.state = AudioDeviceRunState.IDLE
        driver.wait_for(
            lambda: runtime.owner.status.state.value == "failed",
            description="the second decode chunk to fail visibly",
        )
        assert runtime.owner.status.code == "media_offline"
        assert device.closed is True
        button, _slider = _audition(driver, window)
        assert button.isChecked() is False
        assert _session(window, tab_id).observe().editing.history.entry_count == 0
    finally:
        window.hide()
        window.deleteLater()
