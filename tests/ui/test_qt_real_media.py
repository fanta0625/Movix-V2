from __future__ import annotations

from dataclasses import replace
import hashlib
import importlib.util
import os
from pathlib import Path
from queue import Queue
import threading
import time

import pytest

from movix.app import PreviewCoordinator, TimelineEditCoordinator
from movix.core import (
    ContainerStreamBinding,
    FrameRate,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.ui import PreviewErrorKind, PreviewStatus

PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = [
    pytest.mark.skipif(not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"),
    pytest.mark.skipif(
        not PYAV_AVAILABLE,
        reason=(
            "PyAV is not installed; run python -m pip install -e "
            '".[dev,desktop-preview]"'
        ),
    ),
]

FIXTURE_DIRECTORY = Path(__file__).resolve().parents[1] / "fixtures" / "media"
PROJECT_PATH = FIXTURE_DIRECTORY / "preview_project.movix.json"
UNBOUND_LINKED_PROJECT_PATH = (
    FIXTURE_DIRECTORY / "linked_av_unbound_project.movix.json"
)
MEDIA_PATH = FIXTURE_DIRECTORY / "preview_25fps.mp4"
SYNC_PROJECT_PATH = FIXTURE_DIRECTORY / "av_sync_preview_project.movix.json"
MEDIA_SHA256 = "b9e170ef743fbf7fd1c6ada62ba04eaf25f6e899e3a8451b2e3f0f7ee9a00ee7"


def test_committed_media_fixture_hash_and_exact_seek() -> None:
    _ensure_app()
    assert hashlib.sha256(MEDIA_PATH.read_bytes()).hexdigest() == MEDIA_SHA256
    coordinator = _make_preview_coordinator()

    from movix.ui.qt import decode_preview_frame

    first = coordinator.seek(Time.zero())
    assert first.request is not None
    frame_5 = decode_preview_frame(
        first.request,
        project_directory=PROJECT_PATH.parent,
    )

    later = coordinator.seek(Time.seconds("0.4"))
    assert later.request is not None
    frame_40 = decode_preview_frame(
        later.request,
        project_directory=PROJECT_PATH.parent,
    )

    assert first.request.clip_id == "clip-base-a"
    assert first.request.source_frame == 5
    assert frame_5.presentation_time == Time.frames(5, coordinator.edit_rate)
    assert frame_5.image.width() == 160
    assert frame_5.image.height() == 96
    assert later.request.clip_id == "clip-overlay"
    assert later.request.source_frame == 40
    assert frame_40.presentation_time == Time.frames(40, coordinator.edit_rate)
    assert frame_5.image != frame_40.image


def test_absolute_local_media_path_is_used_without_project_directory() -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    from movix.ui.qt import decode_preview_frame

    absolute_request = replace(state.request, uri=str(MEDIA_PATH.resolve()))
    frame = decode_preview_frame(absolute_request, project_directory=None)

    assert frame.media_path == MEDIA_PATH.resolve()
    assert frame.presentation_time == Time.seconds("0.2")


def test_content_clip_switch_crop_gap_overlay_and_outside() -> None:
    coordinator = _make_preview_coordinator()

    base = coordinator.seek(Time.zero())
    overlay = coordinator.seek(Time.seconds("0.2"))
    gap = coordinator.seek(Time.seconds("0.6"))
    second = coordinator.seek(Time.seconds("1.0"))
    adjacent = coordinator.seek(Time.seconds("1.4"))
    outside = coordinator.seek(Time.seconds("1.8"))

    assert base.request is not None
    assert base.request.clip_id == "clip-base-a"
    assert base.request.sample_time == Time.seconds("0.2")
    assert base.request.source_frame == 5
    assert overlay.request is not None
    assert overlay.request.clip_id == "clip-overlay"
    assert overlay.request.sample_time == Time.seconds("1.4")
    assert overlay.request.source_frame == 35
    assert gap.status == PreviewStatus.GAP
    assert gap.request is None
    assert second.request is not None
    assert second.request.clip_id == "clip-base-b"
    assert second.request.sample_time == Time.seconds(1)
    assert second.request.source_frame == 25
    assert adjacent.request is not None
    assert adjacent.request.clip_id == "clip-base-c"
    assert adjacent.request.sample_time == Time.seconds("0.6")
    assert adjacent.request.source_frame == 15
    assert outside.status == PreviewStatus.OUTSIDE
    assert not outside.is_playing


def test_real_adapter_emits_only_latest_generation_and_clip() -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    first = coordinator.seek(Time.zero())
    second = coordinator.seek(Time.seconds(1))
    assert first.request is not None
    assert second.request is not None

    from movix.ui.qt import RealMediaAdapter

    adapter = RealMediaAdapter(project_directory=PROJECT_PATH.parent)
    frames: list[object] = []
    errors: list[object] = []
    adapter.frame_ready.connect(frames.append)
    adapter.error_ready.connect(errors.append)
    adapter.request(first.request)
    adapter.request(second.request)
    _wait_until(lambda: bool(frames or errors))

    assert errors == []
    assert len(frames) == 1
    assert frames[0].generation == second.generation
    assert frames[0].clip_id == "clip-base-b"
    adapter.close()


def test_clear_removes_queued_tasks_and_running_stale_task_cleans_up(
    monkeypatch,
) -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    import movix.ui.qt.real_media as real_media
    from movix.ui.qt import RealMediaAdapter

    original_decode = real_media.decode_preview_frame
    started = threading.Event()
    release = threading.Event()

    def blocking_decode(request, *, project_directory):
        started.set()
        if not release.wait(5):
            raise RuntimeError("test decoder release timed out")
        return original_decode(request, project_directory=project_directory)

    monkeypatch.setattr(real_media, "decode_preview_frame", blocking_decode)
    adapter = RealMediaAdapter(project_directory=PROJECT_PATH.parent)
    frames: list[object] = []
    errors: list[object] = []
    adapter.frame_ready.connect(frames.append)
    adapter.error_ready.connect(errors.append)

    adapter.request(state.request)
    assert started.wait(2)
    for offset in range(1, 10):
        adapter.request(replace(state.request, generation=state.generation + offset))

    assert len(adapter._tasks) == 10
    assert all(not task.autoDelete() for task in adapter._tasks)
    adapter.clear()

    assert len(adapter._tasks) == 1
    release.set()
    _wait_until(lambda: not adapter._tasks)
    assert frames == []
    assert errors == []
    adapter.close()


def test_repeated_request_clear_cycles_do_not_retain_tasks(monkeypatch) -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    import movix.ui.qt.real_media as real_media
    from movix.ui.qt import RealMediaAdapter

    original_decode = real_media.decode_preview_frame
    gates: Queue[threading.Event] = Queue()

    def controlled_decode(request, *, project_directory):
        gate = threading.Event()
        gates.put(gate)
        if not gate.wait(5):
            raise RuntimeError("test decoder release timed out")
        return original_decode(request, project_directory=project_directory)

    monkeypatch.setattr(real_media, "decode_preview_frame", controlled_decode)
    adapter = RealMediaAdapter(project_directory=PROJECT_PATH.parent)

    for round_index in range(5):
        generation = state.generation + round_index * 10
        adapter.request(replace(state.request, generation=generation))
        gate = gates.get(timeout=2)
        for offset in range(1, 6):
            adapter.request(
                replace(state.request, generation=generation + offset)
            )
        adapter.clear()
        assert len(adapter._tasks) == 1
        gate.set()
        _wait_until(lambda: not adapter._tasks)

    assert adapter._tasks == set()
    adapter.close()


def test_close_waits_for_running_task_and_leaves_no_delayed_signals(
    monkeypatch,
    capsys,
) -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    import movix.ui.qt.real_media as real_media
    from movix.ui.qt import RealMediaAdapter

    original_decode = real_media.decode_preview_frame
    started = threading.Event()
    release = threading.Event()

    def blocking_decode(request, *, project_directory):
        started.set()
        if not release.wait(5):
            raise RuntimeError("test decoder release timed out")
        return original_decode(request, project_directory=project_directory)

    monkeypatch.setattr(real_media, "decode_preview_frame", blocking_decode)
    adapter = RealMediaAdapter(project_directory=PROJECT_PATH.parent)
    frames: list[object] = []
    errors: list[object] = []
    adapter.frame_ready.connect(frames.append)
    adapter.error_ready.connect(errors.append)
    adapter.request(state.request)
    assert started.wait(2)
    for offset in range(1, 5):
        adapter.request(replace(state.request, generation=state.generation + offset))

    release_timer = threading.Timer(0.1, release.set)
    release_timer.start()
    started_at = time.monotonic()
    adapter.close()
    elapsed = time.monotonic() - started_at
    release_timer.join()
    _process_events(50)

    assert elapsed >= 0.05
    assert adapter._tasks == set()
    assert adapter._thread_pool.activeThreadCount() == 0
    assert frames == []
    assert errors == []
    captured = capsys.readouterr()
    assert "thread is still running" not in captured.err.lower()
    assert "signal source has been deleted" not in captured.err.lower()


def test_panel_rejects_stale_or_wrong_clip_real_image_and_clears_gap() -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    loading = coordinator.seek(Time.zero())
    assert loading.request is not None

    from movix.ui.qt import ReferencePreviewPanel, decode_preview_frame

    qt_frame = decode_preview_frame(
        loading.request,
        project_directory=PROJECT_PATH.parent,
    )
    accepted = coordinator.accept_frame(qt_frame.to_preview_frame())
    panel = ReferencePreviewPanel()
    timeline = coordinator.project.get_timeline(coordinator.timeline_id)
    panel.configure_timeline(edit_rate=timeline.edit_rate, duration=timeline.duration)
    panel.set_preview_state(accepted)
    assert panel.set_preview_frame(qt_frame)
    assert panel.has_preview_image

    current = coordinator.seek(Time.seconds(1))
    panel.set_preview_state(current)
    assert not panel.has_preview_image
    assert not panel.set_preview_frame(qt_frame)
    assert not panel.set_preview_frame(replace(qt_frame, clip_id="wrong-clip"))

    gap = coordinator.seek(Time.seconds("0.6"))
    panel.set_preview_state(gap)
    assert panel.preview_text.startswith("GAP")
    assert not panel.has_preview_image
    panel.close()


@pytest.mark.parametrize(
    ("uri", "expected_code"),
    [
        ("missing.mp4", "media_file_missing"),
        ("https://example.invalid/video.mp4", "unsupported_media_scheme"),
    ],
)
def test_real_adapter_reports_local_uri_errors(uri: str, expected_code: str) -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    from movix.ui.qt import RealMediaAdapter

    adapter = RealMediaAdapter(project_directory=PROJECT_PATH.parent)
    errors: list[object] = []
    adapter.error_ready.connect(errors.append)
    adapter.request(replace(state.request, uri=uri))
    _wait_until(lambda: bool(errors))

    assert errors[0].kind == PreviewErrorKind.MEDIA
    assert errors[0].code == expected_code
    adapter.close()


def test_real_adapter_reports_invalid_format(tmp_path: Path) -> None:
    _ensure_app()
    invalid_media = tmp_path / "invalid.mp4"
    invalid_media.write_text("not media", encoding="utf-8")
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    from movix.ui.qt import RealMediaAdapter

    adapter = RealMediaAdapter(project_directory=tmp_path)
    errors: list[object] = []
    adapter.error_ready.connect(errors.append)
    adapter.request(replace(state.request, uri=invalid_media.name))
    _wait_until(lambda: bool(errors))

    assert errors[0].kind == PreviewErrorKind.MEDIA
    assert errors[0].code == "media_open_failed"
    adapter.close()


def test_real_adapter_maps_permission_denied_to_media_error(monkeypatch) -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    import av
    from movix.ui.qt import RealMediaAdapter

    def deny_open(*args, **kwargs):
        raise PermissionError("permission denied by test")

    monkeypatch.setattr(av, "open", deny_open)
    adapter = RealMediaAdapter(project_directory=PROJECT_PATH.parent)
    errors: list[object] = []
    adapter.error_ready.connect(errors.append)
    adapter.request(state.request)
    _wait_until(lambda: bool(errors))

    assert errors[0].kind == PreviewErrorKind.MEDIA
    assert errors[0].code == "media_access_denied"
    adapter.close()


def test_multiple_physical_streams_are_selected_by_global_binding() -> None:
    _ensure_app()
    multi_stream_path = FIXTURE_DIRECTORY / "av_multistream.mp4"
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    from movix.ui.qt import decode_preview_frame

    first = decode_preview_frame(
        replace(
            state.request,
            uri=multi_stream_path.name,
            binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
        ),
        project_directory=FIXTURE_DIRECTORY,
    )
    second = decode_preview_frame(
        replace(
            state.request,
            uri=multi_stream_path.name,
            binding=ContainerStreamBinding(2, StreamKind.VIDEO, 3),
        ),
        project_directory=FIXTURE_DIRECTORY,
    )

    assert first.image != second.image


def test_unbound_preview_fails_without_unique_stream_fallback() -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None

    from movix.ui.qt import RealMediaAdapter

    adapter = RealMediaAdapter(project_directory=FIXTURE_DIRECTORY)
    errors: list[object] = []
    adapter.error_ready.connect(errors.append)
    adapter.request(replace(state.request, binding=None))
    _wait_until(lambda: bool(errors))

    assert errors[0].kind == PreviewErrorKind.MEDIA
    assert errors[0].code == "media_binding_missing"
    adapter.close()


def test_unbound_link_edit_stays_dirty_while_media_binding_error_changes_no_domain_state() -> None:
    _ensure_app()
    project = Project.load_json(UNBOUND_LINKED_PROJECT_PATH)
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id="timeline-main",
        project_json_path=UNBOUND_LINKED_PROJECT_PATH,
    )
    from movix.ui import MoveClipIntent
    from movix.ui.qt import RealMediaAdapter, ReferencePreviewPanel

    moved = coordinator.apply_move_intent(
        MoveClipIntent("clip-audio-1", Time.seconds(1))
    )
    assert moved.accepted
    loading = coordinator.preview.seek(Time.seconds(1))
    assert loading.request is not None and loading.request.binding is None
    before_project = project.to_dict()
    before_dirty = coordinator.is_dirty
    adapter = RealMediaAdapter(project_directory=FIXTURE_DIRECTORY)
    errors: list[object] = []
    adapter.error_ready.connect(errors.append)

    adapter.request(loading.request)
    _wait_until(lambda: bool(errors))
    accepted_error = coordinator.preview.accept_error(errors[0])

    assert accepted_error.error is not None
    assert accepted_error.error.code == "media_binding_missing"
    panel = ReferencePreviewPanel()
    panel.set_preview_state(accepted_error)
    assert "media_binding_missing" in panel.preview_text
    assert project.to_dict() == before_project
    assert coordinator.is_dirty == before_dirty
    panel.close()
    adapter.close()


@pytest.mark.parametrize(
    ("binding", "expected_code"),
    [
        (
            ContainerStreamBinding(99, StreamKind.VIDEO, None),
            "media_binding_index_missing",
        ),
        (
            ContainerStreamBinding(0, StreamKind.VIDEO, 999),
            "media_binding_id_mismatch",
        ),
    ],
)
def test_binding_mismatch_never_scans_for_another_stream(
    binding: ContainerStreamBinding,
    expected_code: str,
) -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    state = coordinator.seek(Time.zero())
    assert state.request is not None
    from movix.ui.qt import RealMediaAdapter

    adapter = RealMediaAdapter(project_directory=FIXTURE_DIRECTORY)
    errors: list[object] = []
    adapter.error_ready.connect(errors.append)
    adapter.request(replace(state.request, binding=binding))
    _wait_until(lambda: bool(errors))

    assert errors[0].code == expected_code
    adapter.close()


def test_real_rotated_fixture_applies_saved_clockwise_transform() -> None:
    _ensure_app()
    project = Project.create(name="Rotated preview", project_id="rotated-project")
    asset = project.add_asset(
        asset_id="rotated-asset",
        name="Rotated video",
        uri="video_rotated.mp4",
        streams=(
            VideoStream(
                id="rotated-video",
                duration=Time.seconds("6/25"),
                frame_rate=None,
                display_transform=VideoDisplayTransform(90, False),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
    )
    timeline = project.create_timeline(
        timeline_id="rotated-timeline",
        name="Rotated",
        edit_rate=FrameRate(25, 1),
    )
    project.set_main_timeline(timeline.id)
    editor = project.edit_timeline(timeline.id)
    track = editor.add_track(name="V1", kind=TrackKind.VIDEO)
    editor.insert_media_clip(
        track_id=track.id,
        asset_id=asset.id,
        stream_id="rotated-video",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds("6/25")),
    )
    coordinator = PreviewCoordinator(project=project, timeline_id=timeline.id)
    state = coordinator.seek(Time.zero())
    assert state.request is not None
    assert state.request.display_transform == VideoDisplayTransform(90, False)
    assert state.request.binding == ContainerStreamBinding(0, StreamKind.VIDEO, 1)
    from movix.ui.qt import decode_preview_frame

    frame = decode_preview_frame(
        state.request,
        project_directory=FIXTURE_DIRECTORY,
    )

    assert frame.image.width() == 96
    assert frame.image.height() == 160


@pytest.mark.parametrize(
    ("transform", "expected"),
    [
        (VideoDisplayTransform(0, True), [["#0000ff", "#ff0000"]]),
        (VideoDisplayTransform(90, False), [["#ff0000"], ["#0000ff"]]),
        (VideoDisplayTransform(90, True), [["#0000ff"], ["#ff0000"]]),
    ],
)
def test_qimage_transform_is_mirror_first_then_clockwise_rotation(
    transform: VideoDisplayTransform,
    expected: list[list[str]],
) -> None:
    _ensure_app()
    from PySide6.QtGui import QColor, QImage
    from movix.ui.qt.real_media import _apply_display_transform

    image = QImage(2, 1, QImage.Format.Format_RGB32)
    image.setPixelColor(0, 0, QColor("red"))
    image.setPixelColor(1, 0, QColor("blue"))

    transformed = _apply_display_transform(image, transform)

    actual = [
        [
            transformed.pixelColor(x, y).name()
            for x in range(transformed.width())
        ]
        for y in range(transformed.height())
    ]
    assert actual == expected


def test_real_media_error_preserves_project_history_and_dirty() -> None:
    _ensure_app()
    project = Project.load_json(PROJECT_PATH)
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id="timeline-main",
        project_json_path=PROJECT_PATH,
    )
    state = coordinator.preview.seek(Time.zero())
    assert state.request is not None
    before_project = project.to_dict()
    before_dirty = coordinator.is_dirty

    from movix.ui.qt import RealMediaAdapter

    adapter = RealMediaAdapter(project_directory=PROJECT_PATH.parent)
    errors: list[object] = []
    adapter.error_ready.connect(errors.append)
    adapter.request(replace(state.request, uri="offline.mp4"))
    _wait_until(lambda: bool(errors))
    accepted_error = coordinator.preview.accept_error(errors[0])

    assert accepted_error.status == PreviewStatus.ERROR
    assert accepted_error.error is not None
    assert accepted_error.error.kind == PreviewErrorKind.MEDIA
    assert project.to_dict() == before_project
    assert coordinator.is_dirty == before_dirty
    adapter.close()


def test_edit_undo_redo_invalidates_real_frame_and_uses_current_project() -> None:
    _ensure_app()
    project = Project.load_json(PROJECT_PATH)
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id="timeline-main",
    )
    loading = coordinator.preview.seek(Time.zero())
    assert loading.request is not None

    from movix.ui import MoveClipIntent
    from movix.ui.qt import ReferencePreviewPanel, decode_preview_frame

    qt_frame = decode_preview_frame(
        loading.request,
        project_directory=PROJECT_PATH.parent,
    )
    accepted = coordinator.preview.accept_frame(qt_frame.to_preview_frame())
    panel = ReferencePreviewPanel()
    timeline = project.get_timeline("timeline-main")
    panel.configure_timeline(edit_rate=timeline.edit_rate, duration=timeline.duration)
    panel.set_preview_state(accepted)
    assert panel.set_preview_frame(qt_frame)

    moved = coordinator.apply_move_intent(
        MoveClipIntent(clip_id="clip-base-a", new_start=Time.seconds("0.4"))
    )
    panel.set_preview_state(moved.preview_state)
    assert moved.accepted
    assert moved.preview_state.status == PreviewStatus.GAP
    assert not panel.has_preview_image

    undone = coordinator.undo()
    redone = coordinator.redo()
    assert undone.preview_state.status == PreviewStatus.LOADING
    assert undone.preview_state.request is not None
    assert undone.preview_state.request.clip_id == "clip-base-a"
    assert redone.preview_state.status == PreviewStatus.GAP
    assert loading.generation < moved.preview_state.generation
    assert moved.preview_state.generation < undone.preview_state.generation
    assert undone.preview_state.generation < redone.preview_state.generation
    assert not panel.set_preview_frame(qt_frame)
    panel.close()


def test_playback_video_adapter_decodes_real_flash_and_filters_replacement() -> None:
    _ensure_app()
    project = Project.load_json(SYNC_PROJECT_PATH)
    coordinator = PreviewCoordinator(project=project, timeline_id="sync-timeline")
    first = coordinator.seek(Time.zero())
    assert first.request is not None

    from movix.ui.qt import PyAVVideoDecoderAdapter

    adapter = PyAVVideoDecoderAdapter(project_directory=SYNC_PROJECT_PATH.parent)
    frames = []
    qt_frames = []
    errors = []
    adapter.frame_ready.connect(frames.append)
    adapter.qt_frame_ready.connect(qt_frames.append)
    adapter.error_ready.connect(errors.append)
    adapter.request(first.request)
    _wait_until(lambda: bool(frames))

    assert not errors
    assert frames[0].presentation_time == Time.zero()
    assert qt_frames[0].image.pixelColor(80, 48).red() >= 240

    second_request = replace(
        first.request,
        timeline_time=Time.seconds("0.4"),
        source_time=Time.seconds("0.4"),
        sample_time=Time.seconds("0.4"),
        source_frame=10,
    )
    third_request = replace(
        first.request,
        timeline_time=Time.seconds("0.8"),
        source_time=Time.seconds("0.8"),
        sample_time=Time.seconds("0.8"),
        source_frame=20,
    )
    adapter.request(second_request)
    adapter.request(third_request)
    _wait_until(
        lambda: any(
            frame.presentation_time == third_request.timeline_time for frame in frames
        )
    )
    assert all(
        frame.presentation_time != second_request.timeline_time for frame in frames[1:]
    )
    adapter.close()
    assert adapter.retained_tasks == 0


def _make_preview_coordinator() -> PreviewCoordinator:
    project = Project.load_json(PROJECT_PATH)
    return PreviewCoordinator(project=project, timeline_id="timeline-main")


def _ensure_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait_until(predicate, *, timeout_ms: int = 5_000) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    poll_timer = QTimer()
    poll_timer.setInterval(5)
    poll_timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    timeout_timer = QTimer()
    timeout_timer.setSingleShot(True)
    timeout_timer.timeout.connect(loop.quit)
    poll_timer.start()
    timeout_timer.start(timeout_ms)
    loop.exec()
    poll_timer.stop()
    timeout_timer.stop()
    assert predicate(), f"condition not met within {timeout_ms} ms"


def _process_events(duration_ms: int) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(duration_ms, loop.quit)
    loop.exec()
