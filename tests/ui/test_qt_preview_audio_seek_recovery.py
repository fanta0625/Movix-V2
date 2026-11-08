"""Regression: linked-audio Preview recovers after a deep mouse seek.

Owner: ``movix.ui.qt`` Preview composition over the shared native audio DSP.

The reported defect was repeated buffering while playing a long recording with
an audio track: after a mouse seek to ~220 s the accepted video frame kept
arriving, but the audio refill produced ``audio_output_underrun`` again and
again.  The cause was not the buffer watermarks: the one audio decode session
kept every stream of the container active, so every refill window demuxed all
video packets between the video stream's last keyframe and the requested
position (222 packets at 220 s of ``av_long_seek.mp4``; 6617 on the real 4K
recording).  The fix declares the non-consumed streams ``AVDISCARD_ALL``.

What this test drives, all through formal user paths:

* a real Project opened in the formal ``WorkspaceWindow`` with a 250 s A/V Clip
  bound to a real multi-stream fixture;
* the real Preview Play button, the real playhead slider dragged with the mouse
  (no per-frame keyboard correction) to ~220 s and back to ~100 s, plus pause
  and resume;
* the real production audio composition (``movix.ui.qt.audio_playback``) over
  the native mixer, with only the output-device port replaced by
  ``FakeAudioDevice`` so the device clock is deterministic.

Assertions are structural, never wall-clock: accepted frames near the target,
transport advancing from the device clock, the demux counters of the production
mixer showing no foreign packets for the deep window, no ``preview_playback_*``
error, no ``audio_output_underrun`` diagnostic, an incremented device epoch, and
an unchanged Project/history/revision.

Offscreen evidence: this is not physical sound, DPI, RHI, native dialog or a
strict device-performance gate.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.app import FakeAudioDevice
from movix.app.playback import PlaybackStatus
from movix.core import FrameRate, StreamKind, Time, TrackKind, VideoStream

pytest.importorskip("PySide6")
pytest.importorskip("av")
pytest.importorskip("movix._native")

from tests.ui.support.semantic import (  # noqa: E402
    WorkspaceDriver,
    close_workspace_preview_runtimes,
)

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_FIXTURE = _FIXTURES / "av_long_seek.mp4"
_DEEP_SECONDS = 220
_PAUSED_SEEK_SECONDS = 100
_DEEP_TOLERANCE = Time.seconds(2)


def _project(tmp_path: Path) -> tuple[Path, float]:
    """One verified A/V Asset and a full-length Clip for the long fixture.

    The Clip covers the longest whole edit-frame span both streams carry; the
    fixture's AAC stream ends a few milliseconds before its video stream.
    """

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
    from tests.ui.support.composite import av_clip

    target = local_media_target(str(_FIXTURE.resolve()))
    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    probe = probe_local_media(
        _FIXTURE,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    observation = observe_media_target(
        "asset-long-seek",
        target,
        location=location,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    confirmed = tuple(
        f"{stream.kind.value.lower()}-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind in (StreamKind.VIDEO, StreamKind.AUDIO)
    )
    video_rate = next(
        (
            stream.frame_rate
            for stream in probe.streams
            if stream.kind is StreamKind.VIDEO and stream.frame_rate is not None
        ),
        FrameRate(30, 1),
    )
    project = make_empty_project(
        name="Long seek audio",
        project_id="preview-audio-deep-seek",
        edit_rate=FrameRate(
            int(video_rate.numerator),
            int(video_rate.denominator),
        ),
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-long-seek",
        name="asset-long-seek",
        semantic_media_target=target,
        expected_media_baseline=observation.revision_signature,
        confirmed_stream_ids=confirmed,
    )
    video_stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    audio_stream = next(
        value
        for value in asset.streams
        if value.kind is StreamKind.AUDIO and value.binding is not None
    )
    rate_numerator = int(video_rate.numerator)
    rate_denominator = int(video_rate.denominator)
    stream_end = min(
        value.duration.to_fraction()
        for value in asset.streams
        if value.duration is not None
    )
    edit_frames = int(stream_end * rate_numerator / rate_denominator)
    duration = Time(edit_frames * rate_denominator, rate_numerator)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v1",
        av_clip(
            "clip-long-seek",
            "asset-long-seek",
            video_stream.id,
            audio_stream.id,
            duration=duration,
            timeline_start=Time.zero(),
        ),
    )
    path = tmp_path / "preview-audio-deep-seek.movix"
    project.save_json(path)
    return path, float(duration.to_fraction())


def _open(qt_application: object, project_path: Path):
    from movix.app import Workspace
    from movix.ui.qt import WorkspaceWindow

    workspace = Workspace()
    window = WorkspaceWindow(workspace=workspace)
    window.resize(1_600, 900)
    assert window.open_project(project_path) is not None
    window.show()
    qt_application.processEvents()
    return window, WorkspaceDriver(window, application=qt_application)


def _drag_playhead(driver: WorkspaceDriver, fraction: float) -> None:
    """One mouse-only press/move/release on the Preview playhead slider."""

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider

    slider = driver.preview().find_child(QSlider, "movix-preview-playhead")
    assert slider is not None and slider.isEnabled()
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    handle = slider.style().subControlRect(
        QStyle.ComplexControl.CC_Slider,
        option,
        QStyle.SubControl.SC_SliderHandle,
        slider,
    )
    groove = slider.style().subControlRect(
        QStyle.ComplexControl.CC_Slider,
        option,
        QStyle.SubControl.SC_SliderGroove,
        slider,
    )
    start = handle.center()
    span = groove.width() - handle.width()
    end = QPoint(
        groove.left() + handle.width() // 2 + round(span * fraction),
        start.y(),
    )
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=start)
    driver.process_events()
    QTest.mouseMove(slider, end)
    driver.process_events()
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=end)
    driver.process_events()


def _project_facts(window) -> tuple[object, object, bool]:
    from movix.core import create_project_semantic_snapshot

    state = window.workspace.observe()
    tab = next(value for value in state.tabs if value.is_current)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    return (
        create_project_semantic_snapshot(observation.project),
        observation.state.project_revision,
        observation.state.is_dirty,
    )


def test_deep_mouse_seek_keeps_linked_audio_playing(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt._workspace_preview as workspace_preview
    import movix.ui.qt.audio_playback as audio_playback
    import movix.ui.qt.av_preview_controller as controller_module

    project_path, clip_seconds = _project(tmp_path)
    created_devices: list[FakeAudioDevice] = []

    def _create_device(_parent: object = None) -> FakeAudioDevice:
        device = FakeAudioDevice()
        created_devices.append(device)
        return device

    monkeypatch.setattr(
        workspace_preview,
        "QtAudioDeviceAdapter",
        _create_device,
    )
    monkeypatch.setattr(
        controller_module,
        "QtAudioDeviceAdapter",
        FakeAudioDevice,
    )

    # The production composition boundary: record every audio window the
    # Preview worker actually decodes together with the native demux counters
    # of the mixer that decoded it.
    windows: list[tuple[object, tuple[int, int, int, int]]] = []
    original_mix = audio_playback.decode_and_mix_audio

    def _measured_mix(request, **kwargs):
        mixer = kwargs.get("mixer")
        if mixer is not None:
            mixer.reset_demux_stats()
        chunk = original_mix(request, **kwargs)
        if mixer is not None:
            windows.append((request.timeline_range, tuple(mixer.demux_stats)))
        return chunk

    monkeypatch.setattr(audio_playback, "decode_and_mix_audio", _measured_mix)

    window, driver = _open(qt_application, project_path)
    preview_runtime = window._current_runtime().preview_runtime
    try:
        facts_before = _project_facts(window)
        # The playback stack is composed asynchronously from the admitted
        # Program, so the coordinator owner is observed, never assumed.
        driver.wait_for(
            lambda: (
                preview_runtime.coordinator is not None
                and preview_runtime.coordinator.state.frame is not None
            ),
            description="first accepted Program frame",
            timeout_ms=30_000,
        )
        coordinator = preview_runtime.coordinator
        assert len(created_devices) == 1
        device = created_devices[0]
        preview = driver.preview()

        # Play, then exercise the device clock until the transport moved.
        preview.click_play()
        driver.wait_for(
            lambda: ("start", device.current_epoch) in device.effects,
            description="audio device start for the first epoch",
            timeout_ms=30_000,
        )
        driver.wait_for(
            lambda: device.submitted_frame_count > 0,
            description="first decoded PCM window",
            timeout_ms=30_000,
        )
        playing_position = preview.position()
        device.advance_frames(4_800)
        driver.wait_for(
            lambda: preview.position() > playing_position,
            description="transport to advance from the device clock",
        )
        assert coordinator.state.error is None

        # Mouse-drag deep into the clip: the accepted frame must move near the
        # target and continue to advance from the rebuilt device epoch.
        generation_before_drag = coordinator.state.generation
        epoch_before_seek = device.current_epoch
        _drag_playhead(driver, _DEEP_SECONDS / clip_seconds)
        driver.wait_for(
            lambda: coordinator.state.generation > generation_before_drag,
            description="deep seek to start a new generation",
            timeout_ms=30_000,
        )
        deep_generation = coordinator.state.generation
        driver.wait_for(
            lambda: (
                coordinator.state.frame is not None
                and coordinator.state.visual_status.value == "frame"
                and abs(
                    coordinator.state.position.to_fraction()
                    - Time.seconds(_DEEP_SECONDS).to_fraction()
                )
                <= _DEEP_TOLERANCE.to_fraction()
            ),
            description="accepted Program frame near the deep target",
            timeout_ms=30_000,
        )
        assert preview.error_code() is None, preview.error_code()
        assert coordinator.state.playback_status is PlaybackStatus.PLAYING
        driver.wait_for(
            lambda: device.current_epoch > epoch_before_seek,
            description="audio device epoch rebuilt for the deep window",
            timeout_ms=30_000,
        )
        deep_position = preview.position()
        device.advance_frames(4_800)
        driver.wait_for(
            lambda: preview.position() > deep_position,
            description="transport to advance after the deep seek",
        )

        # The deep window must not demux the container's video stream.  The
        # production mixer reported its own demux counters for that window.
        deep_windows = [
            stats
            for timeline_range, stats in windows
            if timeline_range.start.to_fraction()
            >= Time.seconds(_DEEP_SECONDS - 2).to_fraction()
        ]
        assert deep_windows, "no audio window was decoded for the deep seek"
        for stats in deep_windows:
            consumed_packets, consumed_bytes, foreign_packets, foreign_bytes = stats
            assert consumed_packets > 0 and consumed_bytes > 0
            assert foreign_packets == 0, (
                "a deep audio window demuxed packets this session never decodes"
            )
            assert foreign_bytes == 0
        assert (
            "audio_output_underrun" not in coordinator.state.diagnostics
        ), "the deep seek rebuffered"

        # Pause, seek while paused, then resume: the same run continues.
        preview.click_pause()
        preview.wait_for_playing(False)
        driver.process_events()
        _drag_playhead(driver, _PAUSED_SEEK_SECONDS / clip_seconds)
        driver.wait_for(
            lambda: coordinator.state.generation > deep_generation,
            description="paused seek to start a new generation",
            timeout_ms=30_000,
        )
        preview.click_play()
        driver.wait_for(
            lambda: coordinator.state.playback_status is PlaybackStatus.PLAYING,
            description="resume after the paused seek",
            timeout_ms=30_000,
        )
        resumed_position = preview.position()
        device.advance_frames(4_800)
        driver.wait_for(
            lambda: preview.position() > resumed_position,
            description="transport to advance after resume",
        )
        assert preview.error_code() is None, preview.error_code()
        assert coordinator.state.error is None

        # Preview playback is a read-only consumer of the Project.
        assert _project_facts(window) == facts_before

        assert preview_runtime._audio_decoder is not None
        driver.close_tab(0)
        driver.wait_for(
            lambda: coordinator.state.playback_status is PlaybackStatus.CLOSED,
            description="Preview to close with the tab",
        )
        assert ("close", device.current_epoch) in device.effects
        assert preview_runtime._audio_decoder.retained_tasks == 0
    finally:
        close_workspace_preview_runtimes(window)
        window.hide()
        window.deleteLater()
        if qt_application is not None:
            qt_application.processEvents()
