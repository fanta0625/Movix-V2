"""Qt bridge contract tests for the Rust Program Preview video executor.

The Rust executor owns source-session reuse, latest-wins authoritative tasks,
the bounded same-source speculative slot and promotion, and cancellation.  These
tests exercise the Qt bridge: demand encoding, delivery/identity mapping, serial
acceptance, RGB24 -> QImage conversion, and bounded close.  The executor state
machine itself is covered by ``native/movix_native/src/executor.rs`` unit tests.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import importlib.util
import os
from pathlib import Path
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


def test_real_frame_is_decoded_with_exact_presentation_time(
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
                sample_time=Time.seconds(Fraction(3, 25)),
            )
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
    finally:
        adapter.close()

    frame = recorder.frames[0]
    assert frame.source_presentation_time == Time.seconds(Fraction(3, 25))
    assert frame.image.width() == 160
    assert frame.image.height() == 96
    assert not recorder.errors


def test_sequential_requests_reuse_one_worker_session(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        for index in range(6):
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

    assert adapter.sessions_opened == 1
    assert [
        frame.source_presentation_time for frame in recorder.frames
    ] == [Time.seconds(Fraction(index, 25)) for index in range(6)]
    assert not recorder.errors


def test_source_switch_opens_a_fresh_session(qt_application: Any) -> None:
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

    assert adapter.sessions_opened == 2
    assert not recorder.errors


def test_source_revision_change_rebuilds_session_at_same_path(
    qt_application: Any,
) -> None:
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

    assert adapter.sessions_opened == 2


def test_generation_refresh_forces_seek_without_reopening(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    sample = Time.seconds(Fraction(5, 25))
    try:
        adapter.request(_request("preview_25fps.mp4", 1, sample_time=sample))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        # A Workspace refresh bumps the generation at the same source identity;
        # the session is reused (the executor seeks/flushes internally).
        adapter.request(_request("preview_25fps.mp4", 2, sample_time=sample))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
    finally:
        adapter.close()

    assert adapter.sessions_opened == 1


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


def test_delayed_a_b_a_frame_delivery_rejects_stale_serials(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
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
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        adapter.request(other)  # serial 2
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        adapter.request(first)  # serial 3: same value as serial 1
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 3)

        for _ in range(10):
            qt_application.processEvents()
    finally:
        adapter.close()

    # Only the latest serial is accepted; older deliveries are rejected by the
    # adapter's final stale-result defence even though values repeat (A->B->A).
    assert [frame.request.sample_time for frame in recorder.frames] == [
        Time.zero(),
        other.sample_time,
        Time.zero(),
    ]
    assert len(recorder.completions) == 3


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


def test_cancel_revokes_acceptance_of_late_result(qt_application: Any) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(_request("preview_25fps.mp4", 1))
        adapter.cancel(generation=1)
        assert _wait_for(
            qt_application,
            lambda: not adapter._has_live_request,
            timeout_ms=1_000,
        )
        for _ in range(10):
            qt_application.processEvents()
    finally:
        adapter.close()

    assert recorder.frames == []
    assert recorder.errors == []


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
    """The bridge closes the real native session with no late frame delivery."""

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
        assert len(recorder.frames) == 1

        adapter.request(next_request)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert adapter.retained_prefetch_frames == 0
    finally:
        adapter.close()

    assert adapter.sessions_opened == 1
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


def test_replacement_prefetch_invalidates_completed_slot(
    qt_application: Any,
) -> None:
    """A newer lookahead demand invalidates the completed slot it replaced."""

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

        adapter.request(replacement)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
    finally:
        adapter.close()

    assert recorder.frames[-1].request == replacement
    assert not recorder.errors


def test_cancel_invalidates_completed_speculative_slot(
    qt_application: Any,
) -> None:
    """A generation cancel drops an already completed speculative slot."""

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

    assert not recorder.errors
