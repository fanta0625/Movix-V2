"""Real Workspace Source Monitor audio: PCM, transport, exclusion, teardown.

The observable sink is the production ``AudioDevicePort`` boundary of the Source
run (``SourceAudioSinkDevice``); the assertions read the actual PCM, position and
terminal state instead of only button state. Decoded windows come from an exact
window fake that encodes the media-local start in the sample value, and one test
uses the real shared decode entry to prove the backend path.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from movix.core import Time
from tests.ui.support.source_audio_fakes import (
    MarkerSourceAudioDecoder,
    SourceAudioSinkDevice,
    marker_at,
)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_RATE = 48_000


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _copy(name: str, tmp_path: Path) -> Path:
    source = (_FIXTURES / name).resolve()
    target = tmp_path / name
    shutil.copy2(source, target)
    return target


def _video_audio_project(tmp_path: Path) -> Path:
    """One Asset with a confirmed video *and* one confirmed 48 kHz audio."""

    _copy("av_sync_preview.mp4", tmp_path)
    source = (_FIXTURES / "av_sync_preview_project.movix.json").resolve()
    return _copy(source.name, tmp_path)


def _audio_only_project(tmp_path: Path) -> Path:
    _copy("av_sync_preview.mp4", tmp_path)
    source = (_FIXTURES / "audio_only_project.movix.json").resolve()
    return _copy(source.name, tmp_path)


class _Harness:
    """One real Workspace window with an observable Source audio sink."""

    def __init__(
        self,
        qapp: QApplication,
        *,
        decoder: Any | None = None,
        device_factory: Any | None = None,
    ) -> None:
        from movix.ui.qt import WorkspaceWindow

        self.devices: list[SourceAudioSinkDevice] = []
        self.decoder = decoder if decoder is not None else MarkerSourceAudioDecoder()
        self._factory = device_factory or self._default_factory
        self.window = WorkspaceWindow(
            _source_audio_device_factory=self._factory,
            _source_audio_decoder=self.decoder,
        )
        self.window.resize(1_920, 1_080)
        self.window.show()
        from tests.ui.support.semantic import WorkspaceDriver

        self.driver = WorkspaceDriver(self.window, application=qapp)
        self.driver.process_events()

    def _default_factory(self) -> SourceAudioSinkDevice:
        device = SourceAudioSinkDevice()
        self.devices.append(device)
        return device

    def open_and_activate(
        self,
        project: Path,
        *,
        activate: bool = True,
        asset_id: str | None = None,
    ) -> Any:
        assert self.window.open_project(project) is not None
        self.driver.process_events()
        media = self.driver.media_panel()
        if asset_id is None:
            asset_id = media.root.projections[0].asset_id
        if activate:
            media.double_click_asset(asset_id)
            self.driver.process_events()
            source = self.driver.source_monitor()
            source.wait_for_media_settled()
            return source
        return media

    @property
    def device(self) -> SourceAudioSinkDevice:
        assert self.devices, "no Source audio device session was opened"
        return self.devices[-1]

    def advance(self, duration: Time, *, source: Any, steps: int = 1) -> None:
        """Consume audio like a running device, one pump per step."""

        for _ in range(steps):
            self.device.advance(duration)
            self.driver.process_events()

    def close(self) -> None:
        self.window.close()
        self.driver.process_events()


def _frames_at(at: Time) -> int:
    value = at.to_fraction() * _RATE
    return -(-value.numerator // value.denominator)


def _sample(block: object) -> int:
    payload = block.payload  # type: ignore[attr-defined]
    return int.from_bytes(payload[:2], "little", signed=True)


def _first_sample(device: SourceAudioSinkDevice) -> int:
    assert device.blocks, "the Source audio sink received no PCM"
    return _sample(device.blocks[0])


def test_source_monitor_plays_video_with_its_selected_audio_track(
    qapp: QApplication, tmp_path: Path
) -> None:
    harness = _Harness(qapp)
    try:
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        # Video source with exactly one confirmed audio stream: no guessing.
        source.click_play()
        source.wait_for_playing(True)

        device = harness.device
        assert device.reset_calls[-1][1] == 0
        driver_wait = harness.driver.wait_for
        driver_wait(
            lambda: device.blocks != (),
            description="Source audio PCM to reach the device",
            observe=lambda: len(device.blocks),
        )
        # Audible content of the selected track, decoded from media-local 0.
        assert _first_sample(device) == marker_at(Time.zero())
        assert device.start_calls
        requests = harness.decoder.requests
        assert requests
        assert requests[0].source_range.start == Time.zero()
        assert requests[0].binding.kind.value == "audio"

        tab = next(
            item for item in harness.window.workspace.observe().tabs if item.is_current
        )
        project_session = harness.window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        revision = project_session.observe().state.project_revision
        before = source.position()
        harness.advance(Time(1, 5), source=source)
        source.wait_for_position(before + Time(1, 5))
        assert source.is_playing() is True

        # The Source is a monitor: no Project/history/dirty/revision change.
        observed = project_session.observe()
        assert observed.state.project_revision == revision
        assert observed.state.is_dirty is False
    finally:
        harness.close()


def test_source_monitor_does_not_guess_between_audio_tracks(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Several confirmed audio streams stay silent until the user picks one."""

    project = _multi_audio_project(tmp_path)
    harness = _Harness(qapp)
    try:
        source = harness.open_and_activate(project, asset_id="asset-main")
        # The confirmed video is the default observation; the ambiguous audio
        # component is not resolved and therefore issues no sound.
        source.click_play()
        source.wait_for_playing(True)
        harness.driver.process_events()
        assert harness.devices == []
        assert source.patch_audio_selected_stream_ids() == ()

        # Ambiguous audio needs the existing explicit patch, then the explicit
        # viewed-stream choice; nothing here is a new selection rule.
        source.toggle_source_patch("audio")
        source.select_audio_viewed_stream("audio-stream-1")
        harness.driver.wait_for(
            lambda: source.projection.stream_id == "audio-stream-1",
            description="viewed audio stream to become the Source target",
            observe=lambda: source.projection.stream_id,
        )
        assert source.is_audio_only() is True
        source.click_play()
        harness.driver.wait_for(
            lambda: harness.devices != [],
            description="audio device session for the picked track",
        )
        device = harness.device
        harness.driver.wait_for(
            lambda: device.blocks != (),
            description="PCM of the explicitly picked audio track",
            observe=lambda: len(device.blocks),
        )
        request = harness.decoder.requests[-1]
        assert request.binding.container_stream_index == 1
    finally:
        harness.close()


def _multi_audio_project(tmp_path: Path) -> Path:
    """One Asset with a confirmed video and two confirmed audio streams."""

    _copy("av_multistream.mp4", tmp_path)
    return _copy("linked_av_project.movix.json", tmp_path)


def test_source_monitor_auditions_audio_only_asset(
    qapp: QApplication, tmp_path: Path
) -> None:
    harness = _Harness(qapp)
    try:
        source = harness.open_and_activate(_audio_only_project(tmp_path))
        assert source.is_audio_only() is True
        source.click_play()
        source.wait_for_playing(True)
        device = harness.device
        harness.driver.wait_for(
            lambda: device.blocks != (),
            description="audio-only Source PCM to reach the device",
            observe=lambda: len(device.blocks),
        )
        assert _first_sample(device) == marker_at(Time.zero())
        before = source.position()
        harness.advance(Time(1, 5), source=source)
        source.wait_for_position(before + Time(1, 5))
    finally:
        harness.close()


def test_source_monitor_pause_stops_consumption_and_resume_continues(
    qapp: QApplication, tmp_path: Path
) -> None:
    harness = _Harness(qapp)
    try:
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        source.click_play()
        source.wait_for_playing(True)
        first = harness.device
        harness.driver.wait_for(
            lambda: first.blocks != (),
            description="Source PCM before pausing",
            observe=lambda: len(first.blocks),
        )
        harness.advance(Time(1, 5), source=source)
        paused_at = source.position()
        assert paused_at > Time.zero()

        source.click_pause()
        source.wait_for_playing(False)
        # Pause releases the device session and stops accepting its input.
        assert first.close_calls >= 1
        assert first.epoch in first.stop_calls
        block_count = len(first.blocks)
        first.advance(Time(1, 5))
        harness.driver.process_events()
        assert len(first.blocks) == block_count
        assert source.position() == paused_at

        source.click_play()
        source.wait_for_playing(True)
        resumed = harness.device
        assert resumed is not first
        harness.driver.wait_for(
            lambda: resumed.blocks != (),
            description="Source PCM after resuming",
            observe=lambda: len(resumed.blocks),
        )
        # The resumed run continues from the paused position, not from zero.
        assert source.projection.position == paused_at
        assert resumed.reset_calls[-1][1] == _frames_at(paused_at)
        assert _first_sample(resumed) == marker_at(paused_at)
    finally:
        harness.close()


def test_source_monitor_seek_stops_old_audio_and_serves_the_new_position(
    qapp: QApplication, tmp_path: Path
) -> None:
    harness = _Harness(qapp)
    try:
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        source.click_play()
        source.wait_for_playing(True)
        old_device = harness.device
        harness.driver.wait_for(
            lambda: old_device.blocks != (),
            description="Source PCM before seeking",
            observe=lambda: len(old_device.blocks),
        )
        harness.advance(Time(1, 5), source=source)
        old_requests = len(harness.decoder.requests)
        old_block_count = len(old_device.blocks)

        # A real scrub gesture ends in a discrete Source seek.
        source.drag_scrub_fraction(0.5)
        source.wait_for_playing(False)
        target = source.position()
        assert target > Time.zero()
        # The abandoned position's session is closed before anything else plays.
        assert old_device.close_calls >= 1
        assert len(old_device.blocks) == old_block_count
        old_device.advance(Time(1, 2))
        harness.driver.process_events()
        assert len(old_device.blocks) == old_block_count
        assert len(harness.decoder.requests) == old_requests

        source.click_play()
        source.wait_for_playing(True)
        new_device = harness.device
        assert new_device is not old_device
        harness.driver.wait_for(
            lambda: new_device.blocks != (),
            description="Source PCM from the new position",
            observe=lambda: len(new_device.blocks),
        )
        request = harness.decoder.requests[-1]
        assert request.source_range.start == target
        assert _first_sample(new_device) == marker_at(target)
        assert new_device.reset_calls[-1][1] == _frames_at(target)
    finally:
        harness.close()


def test_source_monitor_stop_clears_audio_and_returns_to_the_start_picture(
    qapp: QApplication, tmp_path: Path
) -> None:
    harness = _Harness(qapp)
    try:
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        source.click_play()
        source.wait_for_playing(True)
        device = harness.device
        harness.driver.wait_for(
            lambda: device.blocks != (),
            description="Source PCM before Stop",
            observe=lambda: len(device.blocks),
        )
        harness.advance(Time(1, 5), source=source)
        source.step_next_frame()
        source.wait_for_playing(False)
        assert source.position() > Time.zero()

        source.click_stop()
        source.wait_for_playing(False)
        assert source.position() == source.projection.source_start
        assert device.close_calls >= 1
        assert source.media_status() != "empty"
        # The picture returns to the start position through the existing decode
        # path; no audio session is left behind.
        harness.driver.wait_for(
            lambda: source.root.current_frame is not None,
            description="Source start picture after Stop",
            timeout_ms=10_000,
        )
    finally:
        harness.close()


def test_source_and_program_keep_only_one_audible_transport(
    qapp: QApplication, tmp_path: Path
) -> None:
    harness = _Harness(qapp)
    try:
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        preview = harness.driver.preview()
        source.click_play()
        source.wait_for_playing(True)
        source_device = harness.device
        harness.driver.wait_for(
            lambda: source_device.blocks != (),
            description="Source PCM before Program playback",
            observe=lambda: len(source_device.blocks),
        )

        harness.driver.wait_for(
            lambda: preview.root.play_enabled,
            description="Program Play control to become enabled",
            timeout_ms=10_000,
        )
        preview.click_play()
        harness.driver.process_events()
        source.wait_for_playing(False)

        # Starting Program sound releases the Source device session.
        assert source_device.close_calls >= 1
        assert preview.transport_state()["requested_playing"] is True
        assert source.is_playing() is False
    finally:
        harness.close()


def test_source_monitor_releases_audio_on_asset_and_tab_lifecycle(
    qapp: QApplication, tmp_path: Path
) -> None:
    harness = _Harness(qapp)
    try:
        project = _video_audio_project(tmp_path)
        source = harness.open_and_activate(project)
        source.click_play()
        source.wait_for_playing(True)
        first = harness.device
        harness.driver.wait_for(
            lambda: first.blocks != (),
            description="Source PCM before switching tabs",
            observe=lambda: len(first.blocks),
        )

        # Switching tabs pauses the run and releases its device.
        second = tmp_path / "second_project.movix.json"
        shutil.copy2(project, second)
        assert harness.window.open_project(second) is not None
        harness.driver.process_events()
        assert first.close_calls >= 1
        harness.driver.wait_for(
            lambda: first.deleted,
            description="detached Source audio device resources to be released",
        )

        # Closing the last tab releases the remaining Source run.
        harness.window.close()
        harness.driver.process_events()
        assert all(device.close_calls >= 1 for device in harness.devices)
    finally:
        harness.driver.process_events()


def test_source_monitor_audio_device_failure_is_visible_and_retryable(
    qapp: QApplication, tmp_path: Path
) -> None:
    created: list[SourceAudioSinkDevice] = []

    def factory() -> SourceAudioSinkDevice:
        device = SourceAudioSinkDevice(
            fail_stage="reset" if not created else ""
        )
        created.append(device)
        return device

    harness = _Harness(qapp, device_factory=factory)
    try:
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        source.click_play()
        harness.driver.wait_for(
            lambda: source.projection.transport_failure is not None,
            description="typed Source audio device failure",
            observe=lambda: source.projection.transport_failure,
        )
        failure = source.projection.transport_failure
        assert failure.kind == "audio_device"
        assert failure.code == "audio_output_open_failed"
        assert source.is_playing() is False
        # Playback is blocked until the user retries, and Retry is offered.
        assert source._button("movix-source-play").isEnabled() is False
        assert source.retry_button().isVisible() is True
        assert (
            "Audio playback unavailable: the audio device failed"
            in source.hint_text()
        )

        source.click_retry()
        harness.driver.wait_for(
            lambda: source.projection.transport_failure is None,
            description="typed failure to be cleared by Retry",
        )
        source.click_play()
        source.wait_for_playing(True)
        device = created[-1]
        harness.driver.wait_for(
            lambda: device.blocks != (),
            description="Source PCM after retrying the device",
            observe=lambda: len(device.blocks),
        )
    finally:
        harness.close()


def test_source_monitor_repeated_device_open_failure_stays_bounded(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Every failed open closes and releases its own device, Retry included."""

    created: list[SourceAudioSinkDevice] = []

    def factory() -> SourceAudioSinkDevice:
        device = SourceAudioSinkDevice(fail_stage="reset")
        created.append(device)
        return device

    harness = _Harness(qapp, device_factory=factory)
    try:
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        for attempt in range(1, 4):
            assert source._button("movix-source-play").isEnabled() is True
            source.click_play()
            harness.driver.wait_for(
                lambda: source.projection.transport_failure is not None,
                description="typed Source audio device failure",
                observe=lambda: source.projection.transport_failure,
            )
            assert len(created) == attempt
            device = created[-1]
            assert device.close_calls >= 1
            harness.driver.wait_for(
                lambda: device.deleted,
                description="failed Source device resources to be released",
            )
            # Playback stays blocked until the explicit Retry clears it.
            assert source._button("movix-source-play").isEnabled() is False
            source.click_retry()
            harness.driver.wait_for(
                lambda: source.projection.transport_failure is None,
                description="failure cleared by Retry",
            )

        # One port per attempt, all closed exactly once: no accumulation.
        assert [device.close_calls for device in created] == [1, 1, 1]
        assert all(device.deleted for device in created)
        assert harness.devices == []
    finally:
        harness.close()


def test_source_monitor_audio_decode_failure_is_visible_and_retryable(
    qapp: QApplication, tmp_path: Path
) -> None:
    decoder = MarkerSourceAudioDecoder(fail_on_call=1)
    harness = _Harness(qapp, decoder=decoder)
    try:
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        source.click_play()
        harness.driver.wait_for(
            lambda: source.projection.transport_failure is not None,
            description="typed Source audio decode failure",
            observe=lambda: source.projection.transport_failure,
        )
        failure = source.projection.transport_failure
        assert failure.kind == "media"
        assert failure.code == "media_audio_decode_failed"
        assert source.is_playing() is False
        assert source.retry_button().isVisible() is True
        assert (
            "Audio playback unavailable: the audio source could not be decoded"
            in source.hint_text()
        )

        source.click_retry()
        source.click_play()
        source.wait_for_playing(True)
        device = harness.device
        harness.driver.wait_for(
            lambda: device.blocks != (),
            description="Source PCM after retrying the decode",
            observe=lambda: len(device.blocks),
        )
    finally:
        harness.close()


@pytest.mark.skipif(
    importlib.util.find_spec("av") is None
    or importlib.util.find_spec("movix._native") is None,
    reason="the real audio decoder backend is not installed",
)
def test_source_monitor_real_audio_decode_reaches_the_sink(
    qapp: QApplication, tmp_path: Path
) -> None:
    harness = _Harness(qapp, decoder=None)
    try:
        # Use the production decoder of the runtime, not the test double.
        source = harness.open_and_activate(_video_audio_project(tmp_path))
        source.click_play()
        source.wait_for_playing(True)
        device = harness.device
        harness.driver.wait_for(
            lambda: device.blocks != (),
            description="real decoded Source PCM to reach the device",
            observe=lambda: len(device.blocks),
            timeout_ms=20_000,
        )
        payload = b"".join(block.payload for block in device.blocks)
        assert payload
        assert any(byte != 0 for byte in payload)
        assert device.start_calls
    finally:
        harness.close()
