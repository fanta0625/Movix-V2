"""Qt adapter contract tests for the persistent Preview video decode worker."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import importlib.util
import os
from pathlib import Path
import threading
import time
from typing import Any

import pytest

import movix.ui.qt.real_media as real_media
from movix.core import (
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    VideoDisplayTransform,
)
from movix.media import (
    DecodedVideoFrame,
    MediaError,
    PreviewVideoDecodeCancelled,
)
from movix.ui import PreviewRequest


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
NATIVE_AVAILABLE = importlib.util.find_spec("movix._native") is not None
pytestmark = pytest.mark.skipif(
    not (PYSIDE6_AVAILABLE and PYAV_AVAILABLE and NATIVE_AVAILABLE),
    reason="PySide6, PyAV, and the native session are required for the real video adapter",
)
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
_HOST_FLAVOR = (
    MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
)


def _target(name: str) -> LocalSemanticMediaTarget:
    normalized = str((MEDIA_ROOT / name).resolve()).replace("\\", "/")
    return LocalSemanticMediaTarget(_HOST_FLAVOR, normalized)


def _request(
    name: str,
    generation: int,
    *,
    sample_time: Time = Time.zero(),
    stream_index: int = 0,
    format_stream_id: int | None = None,
    binding: ContainerStreamBinding | None = None,
    display_transform: VideoDisplayTransform | None = None,
    source_revision: int = 1,
) -> PreviewRequest:
    resolved_binding = (
        binding
        if binding is not None
        else ContainerStreamBinding(
            stream_index,
            StreamKind.VIDEO,
            format_stream_id,
        )
    )
    return PreviewRequest(
        generation=generation,
        timeline_id="test-timeline",
        timeline_time=sample_time,
        track_id="test-track",
        clip_id="test-clip",
        asset_id="test-asset",
        stream_id="test-stream",
        media_target=_target(name),
        source_time=sample_time,
        sample_time=sample_time,
        source_frame=None,
        binding=resolved_binding,
        display_transform=(
            display_transform
            if display_transform is not None
            else VideoDisplayTransform()
        ),
        source_revision=source_revision,
    )


def _wait_for(
    application: Any,
    predicate: Any,
    *,
    timeout_ms: int = 5_000,
) -> bool:
    from PySide6.QtTest import QTest

    elapsed = 0
    while elapsed <= timeout_ms:
        application.processEvents()
        if predicate():
            return True
        QTest.qWait(5)
        elapsed += 5
    application.processEvents()
    return bool(predicate())


class _Recorder:
    def __init__(self) -> None:
        self.frames: list[Any] = []
        self.errors: list[Any] = []
        self.finished: list[Any] = []
        self.completions: list[Any] = []

    def attach(self, adapter: Any) -> None:
        adapter.qt_frame_ready.connect(self.frames.append)
        adapter.error_ready.connect(self.errors.append)
        adapter.worker_finished.connect(self.finished.append)
        adapter._signals.finished.connect(self.completions.append)


def _synthetic_frame(presentation_time: Time) -> DecodedVideoFrame:
    width, height = 2, 2
    line_size = width * 3
    return DecodedVideoFrame(
        presentation_time=presentation_time,
        width=width,
        height=height,
        line_size=line_size,
        payload=bytes([0, 0, 0] * (width * height)),
    )


class _BlockingSession:
    """Session that blocks one target until released or cooperatively cancelled."""

    def __init__(self, source: Any, block_target: Time) -> None:
        self.source = source
        self.block_target = block_target
        self.started = threading.Event()
        self.release = threading.Event()
        self.closed = False
        self.close_calls = 0
        self.seek_count = 0
        self.decoded_frame_count = 0
        self.decode_calls: list[Time] = []

    def decode_at(
        self,
        source_time: Time,
        *,
        generation: int,
        cancelled: Any = None,
    ) -> DecodedVideoFrame:
        self.decode_calls.append(source_time)
        if source_time != self.block_target:
            return _synthetic_frame(source_time)
        self.started.set()
        while not self.release.is_set():
            if cancelled is not None and cancelled():
                raise PreviewVideoDecodeCancelled()
            time.sleep(0.001)
        raise PreviewVideoDecodeCancelled()

    def close(self) -> None:
        self.close_calls += 1
        self.closed = True


class _StuckSession:
    """Session that ignores cooperative cancellation until explicitly released."""

    def __init__(self, source: Any) -> None:
        self.source = source
        self.started = threading.Event()
        self.release = threading.Event()
        self.closed = False
        self.close_calls = 0
        self.seek_count = 0
        self.decoded_frame_count = 0

    def decode_at(
        self,
        source_time: Time,
        *,
        generation: int,
        cancelled: Any = None,
    ) -> DecodedVideoFrame:
        self.started.set()
        self.release.wait()
        raise PreviewVideoDecodeCancelled()

    def close(self) -> None:
        self.close_calls += 1
        self.closed = True


class _ControllableSession:
    """Session whose per-call outcome is scripted for deterministic tests."""

    def __init__(self, behavior: Any) -> None:
        self.source = None
        self._behavior = behavior
        self.calls = 0
        self.closed = False
        self.seek_count = 0
        self.decoded_frame_count = 0

    def decode_at(
        self,
        source_time: Time,
        *,
        generation: int,
        cancelled: Any = None,
    ) -> DecodedVideoFrame:
        index = self.calls
        self.calls += 1
        return self._behavior(index, source_time)

    def close(self) -> None:
        self.closed = True


class _HoldableSession:
    """Session that blocks one scripted target while ignoring cancellation.

    This models a speculative decode that completes after its prefetch was
    superseded; the worker's private slot must reject that late completion by
    identity rather than by the decoder's own cooperative cancellation.
    """

    def __init__(self, hold_target: Time) -> None:
        self.source = None
        self.hold_target = hold_target
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls: list[Time] = []
        self.closed = False
        self.seek_count = 0
        self.decoded_frame_count = 0

    def decode_at(
        self,
        source_time: Time,
        *,
        generation: int,
        cancelled: Any = None,
    ) -> DecodedVideoFrame:
        self.calls.append(source_time)
        if source_time != self.hold_target:
            return _synthetic_frame(source_time)
        self.started.set()
        self.release.wait()
        return _synthetic_frame(source_time)

    def close(self) -> None:
        self.closed = True


def _install_session(monkeypatch: pytest.MonkeyPatch, factory: Any) -> None:
    def open_session(
        source: Any,
        *,
        forward_window: Time,
        cancel_token: Any = None,
    ) -> Any:
        session = factory(source)
        # The adapter reuses a session only while its physical source identity
        # matches, so the fake must expose the exact requested source.
        session.source = source
        return session

    monkeypatch.setattr(real_media, "open_preview_video_session", open_session)


def _probe_raw_deliveries(adapter: Any) -> tuple[list[int], list[int]]:
    """Observe worker-thread emissions without delivering queued callbacks."""

    from PySide6.QtCore import Qt

    frames: list[int] = []
    errors: list[int] = []
    adapter._signals.frame_ready.connect(
        lambda delivery: frames.append(delivery.serial),
        Qt.ConnectionType.DirectConnection,
    )
    adapter._signals.error_ready.connect(
        lambda failure: errors.append(failure.serial),
        Qt.ConnectionType.DirectConnection,
    )
    return frames, errors


def _wait_raw(predicate: Any, *, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.001)
    return bool(predicate())


def test_sequential_requests_reuse_one_worker_session(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media as media_api

    opened: list[Any] = []
    real_open = media_api.open_preview_video_session

    def counting_open(
        source: Any,
        *,
        forward_window: Time,
        cancel_token: Any = None,
    ) -> Any:
        session = real_open(source, forward_window=forward_window)
        opened.append(session)
        return session

    monkeypatch.setattr(real_media, "open_preview_video_session", counting_open)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        for index in range(6):
            # Continuous playback keeps one generation across frames.
            adapter.request(
                _request(
                    "preview_25fps.mp4",
                    1,
                    sample_time=Time.seconds(Fraction(index, 25)),
                )
            )
            assert _wait_for(
                qt_application,
                lambda index=index: len(recorder.frames) == index + 1,
            ), recorder.errors
    finally:
        adapter.close()

    assert len(opened) == 1
    assert opened[0].seek_count == 1
    assert opened[0].closed is True
    assert [
        frame.source_presentation_time for frame in recorder.frames
    ] == [Time.seconds(Fraction(index, 25)) for index in range(6)]
    assert not recorder.errors


def test_cancel_revokes_acceptance_of_late_result(qt_application: Any) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _request("preview_25fps.mp4", 1)
        adapter.request(request)
        adapter.cancel(generation=1)
        assert _wait_for(
            qt_application,
            lambda: adapter._thread._pending is None and not adapter._has_live_request,
            timeout_ms=1_000,
        )
        # Give any already-queued signal a chance to be delivered and rejected.
        for _ in range(10):
            qt_application.processEvents()
    finally:
        adapter.close()

    assert recorder.frames == []
    assert recorder.errors == []


def test_superseded_request_never_publishes_stale_frame(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(_request("preview_25fps.mp4", 1))
        newer = _request(
            "preview_25fps.mp4",
            2,
            sample_time=Time.seconds(Fraction(3, 25)),
        )
        adapter.request(newer)
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
        for _ in range(10):
            qt_application.processEvents()
    finally:
        adapter.close()

    assert [frame.request.generation for frame in recorder.frames] == [2]


def test_decode_failure_maps_to_structured_playback_error(
    qt_application: Any,
    tmp_path: Path,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        missing = tmp_path / "absent.mp4"
        normalized = str(missing).replace("\\", "/")
        request = PreviewRequest(
            generation=1,
            timeline_id="test-timeline",
            timeline_time=Time.zero(),
            track_id="test-track",
            clip_id="test-clip",
            asset_id="test-asset",
            stream_id="test-stream",
            media_target=LocalSemanticMediaTarget(_HOST_FLAVOR, normalized),
            source_time=Time.zero(),
            sample_time=Time.zero(),
            source_frame=None,
            binding=ContainerStreamBinding(0, StreamKind.VIDEO),
            display_transform=VideoDisplayTransform(),
            source_revision=1,
        )
        adapter.request(request)
        assert _wait_for(qt_application, lambda: bool(recorder.errors))
    finally:
        adapter.close()

    assert recorder.frames == []
    assert recorder.errors[0].code == "media_file_missing"
    assert recorder.errors[0].generation == 1


def test_binding_failures_map_to_structured_errors(qt_application: Any) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(
            _request(
                "av_multistream.mp4",
                1,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO),
            )
        )
        assert _wait_for(qt_application, lambda: bool(recorder.errors))
        missing_binding = replace(
            _request("preview_25fps.mp4", 2), binding=None
        )
        adapter.request(missing_binding)
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 2)
    finally:
        adapter.close()

    codes = [error.code for error in recorder.errors]
    assert codes == ["media_binding_kind_mismatch", "media_binding_missing"]


def test_rotation_transform_is_applied_to_the_qt_image(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(
            _request(
                "preview_25fps.mp4",
                1,
                display_transform=VideoDisplayTransform(
                    rotation_degrees_cw=90
                ),
            )
        )
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
    finally:
        adapter.close()

    image = recorder.frames[0].image
    assert (image.width(), image.height()) == (96, 160)


def test_source_switch_opens_a_fresh_session(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media as media_api

    opened: list[Any] = []
    real_open = media_api.open_preview_video_session

    def counting_open(
        source: Any,
        *,
        forward_window: Time,
        cancel_token: Any = None,
    ) -> Any:
        session = real_open(source, forward_window=forward_window)
        opened.append(session)
        return session

    monkeypatch.setattr(real_media, "open_preview_video_session", counting_open)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(_request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.request(
            _request(
                "video_only.mp4",
                2,
                sample_time=Time.seconds(Fraction(1, 25)),
            )
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
    finally:
        adapter.close()

    assert len(opened) == 2
    assert all(session.closed for session in opened)


def test_delayed_a_b_a_frame_delivery_rejects_stale_serials(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ControllableSession(lambda index, time_value: _synthetic_frame(time_value))
    _install_session(monkeypatch, lambda source: session)

    adapter = real_media.PyAVVideoDecoderAdapter()
    raw_frames, raw_errors = _probe_raw_deliveries(adapter)
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        first = _request("preview_25fps.mp4", 7, sample_time=Time.zero())
        other = _request(
            "preview_25fps.mp4",
            7,
            sample_time=Time.seconds(Fraction(1, 25)),
        )
        adapter.request(first)  # serial 1
        assert _wait_raw(lambda: 1 in raw_frames)
        adapter.request(other)  # serial 2
        assert _wait_raw(lambda: 2 in raw_frames)
        adapter.request(first)  # serial 3: same value as serial 1
        assert _wait_raw(lambda: 3 in raw_frames)

        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        for _ in range(10):
            qt_application.processEvents()
    finally:
        adapter.close()

    assert raw_frames[:3] == [1, 2, 3]
    assert raw_errors == []
    assert recorder.errors == []
    assert [frame.request.sample_time for frame in recorder.frames] == [
        Time.zero()
    ]
    # Only the latest serial may report a completed worker.
    assert len(recorder.finished) == 1
    assert len(recorder.completions) == 3


def test_delayed_a_b_a_error_delivery_rejected_for_stale_serial(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def behavior(index: int, time_value: Time) -> DecodedVideoFrame:
        if index == 0:
            raise MediaError("media_decode_failed", "transient failure")
        return _synthetic_frame(time_value)

    session = _ControllableSession(behavior)
    _install_session(monkeypatch, lambda source: session)

    adapter = real_media.PyAVVideoDecoderAdapter()
    raw_frames, raw_errors = _probe_raw_deliveries(adapter)
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        first = _request("preview_25fps.mp4", 7, sample_time=Time.zero())
        other = _request(
            "preview_25fps.mp4",
            7,
            sample_time=Time.seconds(Fraction(1, 25)),
        )
        adapter.request(first)  # serial 1: transient error
        assert _wait_raw(lambda: 1 in raw_errors)
        adapter.request(other)  # serial 2: frame
        assert _wait_raw(lambda: 2 in raw_frames)
        adapter.request(first)  # serial 3: frame again
        assert _wait_raw(lambda: 3 in raw_frames)

        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        for _ in range(10):
            qt_application.processEvents()
    finally:
        adapter.close()

    # The stale serial-1 error must never reach the app or enter ERROR.
    assert recorder.errors == []
    assert [frame.request.sample_time for frame in recorder.frames] == [
        Time.zero()
    ]


def test_close_is_bounded_and_leaves_no_retained_work(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    try:
        adapter.request(_request("preview_25fps.mp4", 1))
        assert adapter.retained_tasks == 1
    finally:
        adapter.close()

    assert adapter.retained_tasks == 0
    assert adapter._thread.isRunning() is False
    assert adapter._thread.isFinished() is True


def test_real_native_adapter_close_reclaims_without_late_delivery(
    qt_application: Any,
) -> None:
    """The worker closes the real native session with no late frame delivery."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    adapter.request(_request("preview_25fps.mp4", 1))
    assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)

    adapter.close()

    assert adapter._thread.isRunning() is False
    assert adapter._thread.isFinished() is True
    assert adapter.retained_tasks == 0
    assert adapter.retained_prefetch_frames == 0
    for _ in range(20):
        qt_application.processEvents()
    assert len(recorder.frames) == 1
    assert recorder.errors == []


def test_same_generation_new_request_supersedes_in_flight_decode(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    block_target = Time.zero()
    session = _BlockingSession(None, block_target)
    _install_session(monkeypatch, lambda source: session)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(
            _request("preview_25fps.mp4", 5, sample_time=block_target)
        )
        assert session.started.wait(2.0), "first decode never started"
        assert len(recorder.frames) == 0

        newer_time = Time.seconds(Fraction(1, 25))
        adapter.request(
            _request("preview_25fps.mp4", 5, sample_time=newer_time)
        )
        # The newer same-generation request must not wait for the blocked
        # older scan; it is published without releasing the old target.
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        assert _wait_for(
            qt_application, lambda: len(recorder.completions) == 2
        )
        assert session.release.is_set() is False
    finally:
        adapter.close()

    assert recorder.frames[0].request.sample_time == newer_time
    assert recorder.frames[0].request.generation == 5
    assert len(recorder.frames) == 1
    assert recorder.errors == []
    completions = {
        completion.serial: completion for completion in recorder.completions
    }
    assert len(completions) == 2
    cancelled = [c.cancelled for c in completions.values()]
    assert sorted(cancelled) == [False, True]


def test_generation_refresh_forces_seek_without_reopening(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media as media_api

    opened: list[Any] = []
    real_open = media_api.open_preview_video_session

    def counting_open(
        source: Any,
        *,
        forward_window: Time,
        cancel_token: Any = None,
    ) -> Any:
        session = real_open(source, forward_window=forward_window)
        opened.append(session)
        return session

    monkeypatch.setattr(real_media, "open_preview_video_session", counting_open)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    sample = Time.seconds(Fraction(5, 25))
    try:
        adapter.request(_request("preview_25fps.mp4", 1, sample_time=sample))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        # A Workspace refresh bumps the generation at the same position; the
        # session must seek/flush instead of continuing stale cursor state.
        adapter.request(_request("preview_25fps.mp4", 2, sample_time=sample))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
    finally:
        adapter.close()

    assert len(opened) == 1
    assert opened[0].seek_count == 2
    assert opened[0].closed is True


def test_source_revision_change_rebuilds_session_at_same_path(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media as media_api

    opened: list[Any] = []
    real_open = media_api.open_preview_video_session

    def counting_open(
        source: Any,
        *,
        forward_window: Time,
        cancel_token: Any = None,
    ) -> Any:
        session = real_open(source, forward_window=forward_window)
        opened.append(session)
        return session

    monkeypatch.setattr(real_media, "open_preview_video_session", counting_open)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    sample = Time.seconds(Fraction(5, 25))
    try:
        adapter.request(
            _request(
                "preview_25fps.mp4",
                1,
                sample_time=sample,
                source_revision=1,
            )
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.request(
            _request(
                "preview_25fps.mp4",
                2,
                sample_time=sample,
                source_revision=2,
            )
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
    finally:
        adapter.close()

    assert len(opened) == 2
    assert opened[0].closed is True
    assert opened[1].closed is True


def test_close_timeout_detaches_then_reclaims_without_late_signal(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(real_media, "_CLOSE_TIMEOUT_MS", 100)
    session = _StuckSession(None)
    _install_session(monkeypatch, lambda source: session)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    thread = adapter._thread
    try:
        adapter.request(_request("preview_25fps.mp4", 1))
        assert session.started.wait(2.0), "stuck decode never started"

        adapter.close()

        assert thread.isRunning() is True
        assert thread in real_media._DETACHED_VIDEO_THREADS
        assert recorder.frames == []
        assert recorder.errors == []
        assert session.closed is False
    finally:
        session.release.set()

    assert _wait_for(
        qt_application,
        lambda: thread.isFinished(),
        timeout_ms=2_000,
    )
    assert _wait_for(
        qt_application,
        lambda: thread not in real_media._DETACHED_VIDEO_THREADS,
        timeout_ms=2_000,
    )
    assert session.closed is True
    assert session.close_calls >= 1
    assert recorder.frames == []


def test_prefetch_retains_one_lookahead_without_delivering_to_panel(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    next_request = _request(
        "preview_25fps.mp4",
        1,
        sample_time=Time.seconds(Fraction(1, 25)),
    )
    try:
        adapter.request(
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.prefetch(next_request)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )
        # A speculative frame stays in the bounded private slot; it is never
        # delivered to the coordinator or panel before promotion.
        for _ in range(10):
            qt_application.processEvents()
        assert len(recorder.frames) == 1
        # The lookahead never ends the authoritative request lifecycle.
        assert len(recorder.finished) == 1

        # The exact matching authoritative request promotes the retained frame.
        adapter.request(next_request)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
    finally:
        adapter.close()

    assert [frame.source_presentation_time for frame in recorder.frames] == [
        Time.zero(),
        Time.seconds(Fraction(1, 25)),
    ]
    assert recorder.frames[-1].request == next_request


def test_prefetched_frame_is_reused_by_the_next_request(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media as media_api

    opened: list[Any] = []
    real_open = media_api.open_preview_video_session

    def counting_open(
        source: Any,
        *,
        forward_window: Time,
        cancel_token: Any = None,
    ) -> Any:
        session = real_open(source, forward_window=forward_window)
        opened.append(session)
        return session

    monkeypatch.setattr(real_media, "open_preview_video_session", counting_open)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    next_request = _request(
        "preview_25fps.mp4",
        1,
        sample_time=Time.seconds(Fraction(1, 25)),
    )
    try:
        adapter.request(
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.prefetch(next_request)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )
        assert len(recorder.frames) == 1

        adapter.request(next_request)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert adapter.retained_prefetch_frames == 0
    finally:
        adapter.close()

    assert len(opened) == 1
    assert opened[0].seek_count == 1
    assert recorder.frames[-1].request == next_request


def test_close_drops_retained_prefetch_frames(qt_application: Any) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.prefetch(
            _request(
                "preview_25fps.mp4",
                1,
                sample_time=Time.seconds(Fraction(1, 25)),
            )
        )
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )
        assert len(recorder.frames) == 1
    finally:
        adapter.close()

    assert adapter.retained_prefetch_frames == 0
    assert adapter.retained_tasks == 0


def test_prefetch_after_close_is_ignored(qt_application: Any) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    adapter.close()

    adapter.prefetch(
        _request("preview_25fps.mp4", 1, sample_time=Time.zero())
    )

    assert adapter.retained_prefetch_frames == 0


def test_superseded_in_flight_prefetch_never_promotes(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A speculative decode finishing after supersede must not become promotable."""

    hold = Time.seconds(Fraction(1, 25))
    session = _HoldableSession(hold)
    _install_session(monkeypatch, lambda source: session)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)

        adapter.prefetch(
            _request("preview_25fps.mp4", 1, sample_time=hold)
        )
        assert session.started.wait(2.0), "speculative decode never started"

        # A new authoritative request invalidates the in-flight speculative
        # work before it can complete.
        adapter.request(
            _request(
                "preview_25fps.mp4",
                1,
                sample_time=Time.seconds(Fraction(2, 25)),
            )
        )
        session.release.set()
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)

        # The late speculative result was dropped by prefetch identity.
        assert adapter.retained_prefetch_frames == 0

        # A later demand equal to the old speculative demand must decode again
        # instead of promoting the superseded result.
        calls_before = len(session.calls)
        adapter.request(
            _request("preview_25fps.mp4", 1, sample_time=hold)
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 3)
        assert len(session.calls) == calls_before + 1
    finally:
        session.release.set()
        adapter.close()

    assert recorder.frames[-1].source_presentation_time == hold
    assert recorder.errors == []


def test_aba_authoritative_request_promotes_retained_speculative_slot(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An A->B->A demand promotes the slot only when P still equals the demand."""

    session = _ControllableSession(
        lambda index, time_value: _synthetic_frame(time_value)
    )
    _install_session(monkeypatch, lambda source: session)

    adapter = real_media.PyAVVideoDecoderAdapter()
    raw_frames, _ = _probe_raw_deliveries(adapter)
    recorder = _Recorder()
    recorder.attach(adapter)
    first = _request("preview_25fps.mp4", 7, sample_time=Time.zero())
    prefetched = _request(
        "preview_25fps.mp4", 7, sample_time=Time.seconds(Fraction(1, 25))
    )
    other = _request(
        "preview_25fps.mp4", 7, sample_time=Time.seconds(Fraction(2, 25))
    )
    try:
        adapter.request(first)  # serial 1
        assert _wait_raw(lambda: 1 in raw_frames)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.prefetch(prefetched)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )

        calls_before_other = session.calls
        adapter.request(other)  # serial 2: must not promote the slot
        assert _wait_raw(lambda: 2 in raw_frames)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert session.calls == calls_before_other + 1
        assert adapter.retained_prefetch_frames == 1

        calls_before_promotion = session.calls
        adapter.request(prefetched)  # serial 3: exact match promotes
        assert _wait_raw(lambda: 3 in raw_frames)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 3)
        assert adapter.retained_prefetch_frames == 0
        # The promoted frame came from the slot, not from another decode.
        assert session.calls == calls_before_promotion
    finally:
        adapter.close()

    assert [
        frame.request.sample_time for frame in recorder.frames
    ] == [Time.zero(), other.sample_time, prefetched.sample_time]
    assert recorder.errors == []


def test_replacement_prefetch_invalidates_completed_slot(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A newer lookahead demand invalidates the completed slot it replaced."""

    session = _ControllableSession(
        lambda index, time_value: _synthetic_frame(time_value)
    )
    _install_session(monkeypatch, lambda source: session)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    first = _request("preview_25fps.mp4", 1, sample_time=Time.zero())
    replaced = _request(
        "preview_25fps.mp4", 1, sample_time=Time.seconds(Fraction(1, 25))
    )
    replacement = _request(
        "preview_25fps.mp4", 1, sample_time=Time.seconds(Fraction(2, 25))
    )
    try:
        adapter.request(first)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.prefetch(replaced)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )

        adapter.prefetch(replacement)
        assert adapter.retained_prefetch_frames == 0
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )

        calls_before = session.calls
        adapter.request(replacement)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert session.calls == calls_before
    finally:
        adapter.close()

    assert recorder.frames[-1].request == replacement
    assert recorder.errors == []


def test_cancel_invalidates_completed_speculative_slot(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A generation cancel drops an already completed speculative slot."""

    session = _ControllableSession(
        lambda index, time_value: _synthetic_frame(time_value)
    )
    _install_session(monkeypatch, lambda source: session)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.prefetch(
            _request(
                "preview_25fps.mp4", 1, sample_time=Time.seconds(Fraction(1, 25))
            )
        )
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )

        adapter.cancel(generation=2)
        assert adapter.retained_prefetch_frames == 0
    finally:
        adapter.close()

    assert recorder.errors == []


class _InstrumentedSession:
    """Real native session held open mid-scan by the production cancel probe.

    The wrapper delegates every decode to the real ``PreviewVideoSession``; the
    only added behavior is pausing the worker once, inside the cooperative
    cancel predicate the worker already passes to the native session, so a test
    can cancel/supersede/close while a real FFmpeg scan is provably in flight.
    """

    def __init__(
        self,
        session: Any,
        mid_scan: threading.Event,
        resume: threading.Event,
        scans: list[int],
        *,
        threshold: int = 5,
    ) -> None:
        self._session = session
        self._mid_scan = mid_scan
        self._resume = resume
        self._scans = scans
        self._threshold = threshold

    @property
    def source(self) -> Any:
        return self._session.source

    @property
    def closed(self) -> bool:
        return bool(self._session.closed)

    def decode_at(
        self,
        source_time: Time,
        *,
        generation: int,
        cancelled: Any = None,
    ) -> Any:
        checks = 0
        paused = False

        def probe() -> bool:
            nonlocal checks, paused
            checks += 1
            if not paused and checks >= self._threshold:
                paused = True
                self._mid_scan.set()
                # Releasing the GIL here lets the owning thread act while the
                # native scan is still in flight.
                self._resume.wait(timeout=2.0)
            if cancelled is None:
                return False
            return bool(cancelled())

        try:
            return self._session.decode_at(
                source_time,
                generation=generation,
                cancelled=probe,
            )
        finally:
            self._scans.append(int(self._session.decoded_frame_count))

    def close(self) -> None:
        self._session.close()


def _write_long_gop_media(path: Path) -> Path:
    """Write one all-frames-after-first-keyframe fixture for scan-abort tests."""

    import av

    width, height, frames = 1_920, 1_080, 300
    container = av.open(str(path), mode="w")
    stream = container.add_stream("libx264", rate=25)
    stream.width = width
    stream.height = height
    stream.pix_fmt = "yuv420p"
    stream.codec_context.gop_size = frames
    stream.codec_context.max_b_frames = 0
    stream.options = {"preset": "ultrafast", "crf": "34"}
    try:
        for index in range(frames):
            frame = av.VideoFrame(width, height, "yuv420p")
            frame.pts = index
            frame.time_base = Fraction(1, 25)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    finally:
        container.close()
    return path


def _request_for_path(
    path: Path,
    generation: int,
    *,
    sample_time: Time,
    source_revision: int = 1,
) -> PreviewRequest:
    normalized = str(path.resolve()).replace("\\", "/")
    return PreviewRequest(
        generation=generation,
        timeline_id="test-timeline",
        timeline_time=sample_time,
        track_id="test-track",
        clip_id="test-clip",
        asset_id="test-asset",
        stream_id="test-stream",
        media_target=LocalSemanticMediaTarget(_HOST_FLAVOR, normalized),
        source_time=sample_time,
        sample_time=sample_time,
        source_frame=None,
        binding=ContainerStreamBinding(0, StreamKind.VIDEO),
        display_transform=VideoDisplayTransform(),
        source_revision=source_revision,
    )


@pytest.fixture(scope="module")
def long_gop_media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("native-long-gop")
    return _write_long_gop_media(directory / "long_gop.mp4")


def _install_instrumented_session(
    monkeypatch: pytest.MonkeyPatch,
    mid_scan: threading.Event,
    resume: threading.Event,
    scans: list[int],
) -> None:
    import movix.media as media_api

    real_open = media_api.open_preview_video_session

    def open_session(
        source: Any,
        *,
        forward_window: Time,
        cancel_token: Any = None,
    ) -> Any:
        real = real_open(
            source,
            forward_window=forward_window,
            cancel_token=cancel_token,
        )
        return _InstrumentedSession(real, mid_scan, resume, scans)

    monkeypatch.setattr(real_media, "open_preview_video_session", open_session)


def test_cancel_aborts_a_real_native_in_flight_scan(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
    long_gop_media: Path,
) -> None:
    """A cancel stops a real FFmpeg scan at the worker predicate.

    The abort is observed by the cooperative Python predicate the worker passes
    to the native scan, not by the FFmpeg I/O interrupt callback.
    """

    mid_scan = threading.Event()
    resume = threading.Event()
    scans: list[int] = []
    _install_instrumented_session(monkeypatch, mid_scan, resume, scans)
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    far = Time.seconds(Fraction(299, 25))
    try:
        adapter.request(_request_for_path(long_gop_media, 3, sample_time=far))
        assert mid_scan.wait(2.0), "native scan never reached mid-flight"
        adapter.cancel(generation=3)
        resume.set()
        assert _wait_for(
            qt_application,
            lambda: any(entry.cancelled for entry in recorder.completions),
            timeout_ms=2_000,
        )
        for _ in range(20):
            qt_application.processEvents()
        assert recorder.frames == []
        # The scan was aborted well before the 300-frame fixture finished.
        assert scans and scans[0] < 300
    finally:
        resume.set()
        adapter.close()


def test_same_generation_supersede_does_not_wait_for_real_native_scan(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
    long_gop_media: Path,
) -> None:
    """A newer same-generation demand is served without finishing the old scan."""

    mid_scan = threading.Event()
    resume = threading.Event()
    scans: list[int] = []
    _install_instrumented_session(monkeypatch, mid_scan, resume, scans)
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    far = Time.seconds(Fraction(299, 25))
    near = Time.seconds(Fraction(1, 25))
    try:
        adapter.request(_request_for_path(long_gop_media, 5, sample_time=far))
        assert mid_scan.wait(2.0), "native scan never reached mid-flight"
        adapter.request(_request_for_path(long_gop_media, 5, sample_time=near))
        resume.set()
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        assert recorder.frames[0].request.sample_time == near
        # The superseded far scan did not run to completion.
        assert scans and scans[0] < 300
    finally:
        resume.set()
        adapter.close()


def test_close_aborts_a_real_native_scan_without_detached_worker(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
    long_gop_media: Path,
) -> None:
    """Close aborts a real scan at the cooperative predicate and reclaims it."""

    mid_scan = threading.Event()
    resume = threading.Event()
    scans: list[int] = []
    _install_instrumented_session(monkeypatch, mid_scan, resume, scans)
    monkeypatch.setattr(real_media, "_CLOSE_TIMEOUT_MS", 1_000)
    adapter = real_media.PyAVVideoDecoderAdapter()
    thread = adapter._thread
    try:
        adapter.request(
            _request_for_path(
                long_gop_media,
                7,
                sample_time=Time.seconds(Fraction(299, 25)),
            )
        )
        assert mid_scan.wait(2.0), "native scan never reached mid-flight"

        def release_after_close() -> None:
            time.sleep(0.05)
            resume.set()

        threading.Thread(target=release_after_close, daemon=True).start()
        adapter.close()
        assert thread.isFinished() is True
        assert thread not in real_media._DETACHED_VIDEO_THREADS
        assert scans and scans[0] < 300
    finally:
        resume.set()
        adapter.close()
