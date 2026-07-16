from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

from movix.app import (
    AVPreviewCoordinator,
    FakePlaybackClock,
    MonotonicPlaybackClock,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackPortFailure,
    PlaybackStatus,
    TimelineEditCoordinator,
)
from movix.core import Project, Time
from movix.ui import MoveClipIntent


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = [
    pytest.mark.skipif(not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"),
    pytest.mark.skipif(not PYAV_AVAILABLE, reason="PyAV is not installed"),
]

MEDIA_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "media"
VIDEO_PROJECT = MEDIA_ROOT / "preview_project.movix.json"
SYNC_PROJECT = MEDIA_ROOT / "av_sync_preview_project.movix.json"


def test_controller_uses_one_av_state_timer_and_exact_qimage_identity() -> None:
    _ensure_app()
    project = Project.load_json(VIDEO_PROJECT)
    timeline = project.get_timeline(project.main_timeline_id)
    clock = FakePlaybackClock()

    from movix.ui.qt import (
        PyAVVideoDecoderAdapter,
        QtAVPreviewController,
        ReferencePreviewPanel,
    )

    video = PyAVVideoDecoderAdapter(project_directory=VIDEO_PROJECT.parent)
    av = AVPreviewCoordinator(
        project=project,
        timeline_id=timeline.id,
        clock=clock,
        video_decoder=video,
    )
    panel = ReferencePreviewPanel()
    panel.configure_timeline(edit_rate=timeline.edit_rate, duration=timeline.duration)
    controller = QtAVPreviewController(
        coordinator=av,
        panel=panel,
        audio_decoder=None,
        video_decoder=video,
        audio_device=None,
    )

    panel.play_requested.emit()
    assert controller.timer_active
    _wait_until(lambda: panel.has_preview_image)
    assert panel.av_state is av.state
    assert av.state.position == Time.zero()
    old_frame = panel.qt_av_frame
    assert old_frame is not None

    panel.pause_requested.emit()
    assert not controller.timer_active
    panel.seek_requested.emit(Time.seconds("0.4"))
    assert av.state.position == Time.seconds("0.4")
    assert not panel.set_av_preview_frame(old_frame)

    for frame in range(20):
        panel.play_requested.emit()
        panel.pause_requested.emit()
        panel.seek_requested.emit(Time(frame, 25))
    controller.close()
    assert controller.is_closed
    assert not controller.timer_active
    assert video.retained_tasks == 0
    panel.close()


def test_edit_rejection_refreshes_formal_state_without_project_or_history_change() -> None:
    _ensure_app()
    project = Project.load_json(VIDEO_PROJECT)
    timeline = project.get_timeline(project.main_timeline_id)

    from movix.ui.qt import (
        PyAVVideoDecoderAdapter,
        QtAVPreviewController,
        ReferencePreviewPanel,
    )

    video = PyAVVideoDecoderAdapter(project_directory=VIDEO_PROJECT.parent)
    av = AVPreviewCoordinator(
        project=project,
        timeline_id=timeline.id,
        clock=FakePlaybackClock(),
        video_decoder=video,
    )
    editing = TimelineEditCoordinator(
        project=project,
        timeline_id=timeline.id,
        av_preview=av,
    )
    panel = ReferencePreviewPanel()
    panel.configure_timeline(edit_rate=timeline.edit_rate, duration=timeline.duration)
    controller = QtAVPreviewController(
        coordinator=av,
        panel=panel,
        audio_decoder=None,
        video_decoder=video,
        audio_device=None,
    )
    before_project = project.to_dict()
    av.play()
    old_generation = av.state.generation

    result = editing.apply_move_intent(
        MoveClipIntent(clip_id="missing-clip", new_start=Time.zero())
    )
    assert not result.accepted
    assert result.av_preview_state is av.state
    assert av.state.generation == old_generation + 1
    assert av.state.requested_playing
    assert project.to_dict() == before_project
    assert not editing.is_dirty
    controller.display_state(av.state)
    assert panel.av_state is av.state
    assert controller.timer_active

    controller.accept_error(
        PlaybackError(
            generation=av.state.generation,
            device_epoch=av.state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_file_missing",
            message="fixture offline",
        )
    )
    assert "ERROR [media/media_file_missing]" in panel.preview_text
    assert av.state.requested_playing
    assert not panel.play_enabled
    assert not panel.pause_enabled
    assert panel.retry_enabled
    assert panel.seek_enabled
    assert project.to_dict() == before_project
    assert not editing.is_dirty
    panel.retry_requested.emit()
    assert av.state.playback_status is not PlaybackStatus.ERROR
    controller.close()
    assert video.retained_tasks == 0
    panel.close()


def test_formal_linked_av_controller_uses_real_qt_audio_observation() -> None:
    _ensure_app()
    project = Project.load_json(SYNC_PROJECT)
    timeline = project.get_timeline(project.main_timeline_id)
    before_project = project.to_dict()

    from movix.ui.qt import (
        PyAVAudioDecoderAdapter,
        PyAVVideoDecoderAdapter,
        QtAudioDeviceAdapter,
        QtAVPreviewController,
        ReferencePreviewPanel,
    )

    try:
        device = QtAudioDeviceAdapter()
    except PlaybackPortFailure as error:
        pytest.skip(f"real audio output unavailable: {error.code}")
    audio = PyAVAudioDecoderAdapter(project_directory=SYNC_PROJECT.parent)
    video = PyAVVideoDecoderAdapter(project_directory=SYNC_PROJECT.parent)
    av = AVPreviewCoordinator(
        project=project,
        timeline_id=timeline.id,
        clock=MonotonicPlaybackClock(),
        audio_device=device,
        audio_decoder=audio,
        video_decoder=video,
    )
    editing = TimelineEditCoordinator(
        project=project,
        timeline_id=timeline.id,
        av_preview=av,
    )
    panel = ReferencePreviewPanel()
    panel.configure_timeline(edit_rate=timeline.edit_rate, duration=timeline.duration)
    controller = QtAVPreviewController(
        coordinator=av,
        panel=panel,
        audio_decoder=audio,
        video_decoder=video,
        audio_device=device,
    )

    controller.play()
    _wait_until(
        lambda: av.state.playback_status is PlaybackStatus.PLAYING,
        timeout_ms=5_000,
    )
    _wait_until(lambda: av.state.position >= Time(1, 20), timeout_ms=5_000)
    controller.pause()
    paused = av.state.position
    assert paused >= Time(1, 20)
    controller.play()
    old_generation = av.state.generation
    old_epoch = av.state.device_epoch
    rejected = editing.apply_move_intent(
        MoveClipIntent(clip_id="missing-clip", new_start=Time.zero())
    )
    assert not rejected.accepted
    assert rejected.av_preview_state is av.state
    assert av.state.generation == old_generation + 1
    assert av.state.device_epoch == old_epoch + 1
    assert av.state.requested_playing
    controller.display_state(av.state)
    controller.seek(Time.seconds(1))
    assert av.state.position == Time.seconds(1)
    assert project.to_dict() == before_project
    controller.close()
    assert audio.retained_tasks == 0
    assert video.retained_tasks == 0
    assert not controller.timer_active
    panel.close()


def _ensure_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait_until(predicate, *, timeout_ms: int = 3_000) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(5)
    poll.timeout.connect(lambda: loop.quit() if predicate() else None)
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.setInterval(timeout_ms)
    timeout.timeout.connect(loop.quit)
    poll.start()
    timeout.start()
    loop.exec()
    poll.stop()
    timeout.stop()
    assert predicate(), f"condition not met within {timeout_ms} ms"
