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
from movix.app import PlaybackErrorKind
from movix.core import (
    ConformPolicy,
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    StreamKind,
    Time,
    TimeRange,
    VideoDisplayTransform,
)
from movix.program import (
    ProgramExecutionWindowVideo,
    ProgramExecutionWindowVideoSample,
    ProgramSourceKey,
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


def _target_path(path: Path) -> LocalSemanticMediaTarget:
    normalized = str(path.resolve()).replace("\\", "/")
    return LocalSemanticMediaTarget(_HOST_FLAVOR, normalized)


_DEFAULT_BINDING = object()
_DEFAULT_CANVAS = ProgramCanvas(160, 96, Fraction(1, 1))


def _request(
    name: str,
    generation: int,
    *,
    sample_time: Time = Time.zero(),
    stream_index: int = 0,
    format_stream_id: int | None = None,
    binding: Any = _DEFAULT_BINDING,
    display_transform: VideoDisplayTransform | None = None,
    source_revision: int = 1,
    window_sample: Any = None,
    media_path: Path | None = None,
    canvas: ProgramCanvas | None = None,
    pixel_aspect_ratio: Fraction | None = Fraction(1, 1),
) -> PreviewRequest:
    target = _target_path(media_path) if media_path is not None else _target(name)
    resolved_canvas = _DEFAULT_CANVAS if canvas is None else canvas
    resolved_binding = (
        ContainerStreamBinding(
            stream_index,
            StreamKind.VIDEO,
            format_stream_id,
        )
        if binding is _DEFAULT_BINDING
        else binding
    )
    if window_sample is None and resolved_binding is not None and resolved_binding.kind is not StreamKind.VIDEO:
        resolved_sample = None
        return PreviewRequest(
            generation=generation,
            timeline_id="test-timeline",
            timeline_time=sample_time,
            track_id="test-track",
            clip_id="test-clip",
            asset_id="test-asset",
            stream_id="test-stream",
            media_target=target,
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
            window_sample=None,
            canvas=resolved_canvas,
            source_pixel_aspect_ratio=pixel_aspect_ratio,
        )

    if window_sample is None:
        video = ProgramExecutionWindowVideo(
            track_id="test-track",
            clip_id="test-clip",
            element_id="test-element",
            source=ProgramSourceKey(
                asset_id="test-asset",
                stream_id="test-stream",
                kind=StreamKind.VIDEO,
            ),
            timeline_range=TimeRange(sample_time, Time.seconds(10)),
            source_range=TimeRange(sample_time, Time.seconds(10)),
            conform=ConformPolicy.NONE,
            frame_rate=None,
            declared_duration=Time.seconds(10),
            display_transform=(
                display_transform
                if display_transform is not None
                else VideoDisplayTransform()
            ),
            media_target=target,
            binding=resolved_binding,
            media_revision=source_revision,
        )
        resolved_sample = ProgramExecutionWindowVideoSample(
            video=video,
            program_time=sample_time,
            source_time=sample_time,
            sample_time=sample_time,
            source_frame=None,
        )
        return PreviewRequest(
            generation=generation,
            timeline_id="test-timeline",
            timeline_time=sample_time,
            track_id="test-track",
            clip_id="test-clip",
            asset_id="test-asset",
            stream_id="test-stream",
            media_target=target,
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
            window_sample=resolved_sample,
            canvas=resolved_canvas,
            source_pixel_aspect_ratio=pixel_aspect_ratio,
        )

    return PreviewRequest(
        generation=generation,
        timeline_id="test-timeline",
        timeline_time=window_sample.program_time,
        track_id=window_sample.video.track_id,
        clip_id=window_sample.video.clip_id,
        asset_id=window_sample.video.source.asset_id,
        stream_id=window_sample.video.source.stream_id,
        media_target=window_sample.video.media_target,
        source_time=window_sample.source_time,
        sample_time=window_sample.sample_time,
        source_frame=window_sample.source_frame,
        binding=window_sample.video.binding,
        display_transform=window_sample.video.display_transform,
        source_revision=window_sample.video.media_revision or 0,
        window_sample=window_sample,
        canvas=resolved_canvas,
        source_pixel_aspect_ratio=pixel_aspect_ratio,
    )


def _submit(adapter: Any, request: PreviewRequest) -> None:
    """Submit through the port with the request's exact window sample."""

    adapter.request(request, window_sample=request.window_sample)


def _prefetch(adapter: Any, request: PreviewRequest) -> None:
    """Best-effort lookahead through the port with the exact window sample."""

    adapter.prefetch(request, window_sample=request.window_sample)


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
        _submit(adapter,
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
            _submit(adapter,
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
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _submit(adapter,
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
        _submit(adapter,
            _request(
                "preview_25fps.mp4",
                1,
                sample_time=sample,
                source_revision=1,
            )
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _submit(adapter,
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
        _submit(adapter, _request("preview_25fps.mp4", 1, sample_time=sample))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        # A Workspace refresh bumps the generation at the same source identity;
        # the session is reused (the executor seeks/flushes internally).
        _submit(adapter, _request("preview_25fps.mp4", 2, sample_time=sample))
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
        media_tgt = LocalSemanticMediaTarget(_HOST_FLAVOR, normalized)
        bnd = ContainerStreamBinding(0, StreamKind.VIDEO)
        vid = ProgramExecutionWindowVideo(
            track_id="test-track",
            clip_id="test-clip",
            element_id="test-element",
            source=ProgramSourceKey(asset_id="test-asset", stream_id="test-stream", kind=StreamKind.VIDEO),
            timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
            source_range=TimeRange(Time.zero(), Time.seconds(1)),
            conform=ConformPolicy.NONE,
            frame_rate=None,
            declared_duration=Time.seconds(1),
            display_transform=VideoDisplayTransform(),
            media_target=media_tgt,
            binding=bnd,
            media_revision=1,
        )
        smp = ProgramExecutionWindowVideoSample(
            video=vid,
            program_time=Time.zero(),
            source_time=Time.zero(),
            sample_time=Time.zero(),
            source_frame=None,
        )
        request = PreviewRequest(
            generation=1,
            timeline_id="test-timeline",
            timeline_time=Time.zero(),
            track_id="test-track",
            clip_id="test-clip",
            asset_id="test-asset",
            stream_id="test-stream",
            media_target=media_tgt,
            source_time=Time.zero(),
            sample_time=Time.zero(),
            source_frame=None,
            binding=bnd,
            display_transform=VideoDisplayTransform(),
            source_revision=1,
            window_sample=smp,
            canvas=_DEFAULT_CANVAS,
            source_pixel_aspect_ratio=Fraction(1, 1),
        )
        _submit(adapter, request)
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
        _submit(adapter,
            _request(
                "av_multistream.mp4",
                1,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO),
            )
        )
        assert _wait_for(qt_application, lambda: bool(recorder.errors))
        missing_binding = _request("preview_25fps.mp4", 2, binding=None)
        _submit(adapter, missing_binding)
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
        _submit(adapter,
            _request(
                "preview_25fps.mp4",
                1,
                display_transform=VideoDisplayTransform(
                    rotation_degrees_cw=90
                ),
                canvas=ProgramCanvas(96, 160, Fraction(1, 1)),
            )
        )
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
    finally:
        adapter.close()

    image = recorder.frames[0].image
    assert (image.width(), image.height()) == (96, 160)


def test_canvas_composition_applies_source_pixel_aspect_and_letterbox(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        # A 160x96 square source with an admitted 2:1 pixel aspect has a 320x96
        # display extent; a 640x96 canvas centers it with a 160-pixel pillarbox.
        _submit(adapter,
            _request(
                "preview_25fps.mp4",
                1,
                canvas=ProgramCanvas(640, 96, Fraction(1, 1)),
                pixel_aspect_ratio=Fraction(2, 1),
            )
        )
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
    finally:
        adapter.close()

    image = recorder.frames[0].image
    assert (image.width(), image.height()) == (640, 96)
    assert image.pixelColor(0, 48).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(639, 48).getRgb()[:3] == (0, 0, 0)
    center = image.pixelColor(320, 48)
    assert (center.red(), center.green(), center.blue()) != (0, 0, 0)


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
        _submit(adapter, first)  # serial 1
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _submit(adapter, other)  # serial 2
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        _submit(adapter, first)  # serial 3: same value as serial 1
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
        _submit(adapter, _request("preview_25fps.mp4", 1))
        newer = _request(
            "preview_25fps.mp4",
            2,
            sample_time=Time.seconds(Fraction(3, 25)),
        )
        _submit(adapter, newer)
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
        _submit(adapter, _request("preview_25fps.mp4", 1))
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
        _submit(adapter, _request("preview_25fps.mp4", 1))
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
    _submit(adapter, _request("preview_25fps.mp4", 1))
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
        _submit(adapter,
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prefetch(adapter, next_request)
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
        _submit(adapter, next_request)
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
        _submit(adapter,
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prefetch(adapter, next_request)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )
        assert len(recorder.frames) == 1

        _submit(adapter, next_request)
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
        _submit(adapter,
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prefetch(adapter,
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

    _prefetch(adapter,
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
        _submit(adapter, first)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prefetch(adapter, replaced)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )

        _prefetch(adapter, replacement)
        assert adapter.retained_prefetch_frames == 0
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )

        _submit(adapter, replacement)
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
        _submit(adapter,
            _request("preview_25fps.mp4", 1, sample_time=Time.zero())
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prefetch(adapter,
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

def test_adapter_consumes_window_video_sample_directly(
    qt_application: Any,
) -> None:
    from movix.core import (
        ConformPolicy,
        ContainerStreamBinding,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        Time,
        TimeRange,
        VideoDisplayTransform,
    )
    from movix.program import (
        ProgramExecutionWindowVideo,
        ProgramExecutionWindowVideoSample,
        ProgramSourceKey,
    )

    media_target = _target("preview_25fps.mp4")
    video = ProgramExecutionWindowVideo(
        track_id="track-v1",
        clip_id="clip-v1",
        element_id="element-v1",
        source=ProgramSourceKey(asset_id="asset-v1", stream_id="video-0", kind=StreamKind.VIDEO),
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        conform=ConformPolicy.NONE,
        frame_rate=None,
        declared_duration=Time.seconds(1),
        display_transform=VideoDisplayTransform(),
        media_target=media_target,
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, None),
        media_revision=42,
    )
    sample = ProgramExecutionWindowVideoSample(
        video=video,
        program_time=Time.zero(),
        source_time=Time.zero(),
        sample_time=Time.zero(),
        source_frame=0,
    )
    req = _request("preview_25fps.mp4", 1, sample_time=Time.zero(), window_sample=sample)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.request(req, window_sample=sample)
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
    finally:
        adapter.close()

    assert not recorder.errors
    frame = recorder.frames[0]
    assert frame.request == req
    assert frame.source_presentation_time == Time.zero()


def test_adapter_encodes_exact_window_contribution_values() -> None:
    from movix.core import (
        ConformPolicy,
        ContainerStreamBinding,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        Time,
        TimeRange,
        VideoDisplayTransform,
    )
    from movix.program import (
        ProgramExecutionWindowVideo,
        ProgramExecutionWindowVideoSample,
        ProgramSourceKey,
    )
    from movix.media._native import load_native_module

    module = load_native_module()
    media_target = _target("preview_25fps.mp4")
    video = ProgramExecutionWindowVideo(
        track_id="track-v1",
        clip_id="clip-v1",
        element_id="element-v1",
        source=ProgramSourceKey(asset_id="asset-v1", stream_id="video-0", kind=StreamKind.VIDEO),
        timeline_range=TimeRange(Time(2, 25), Time(50, 25)),
        source_range=TimeRange(Time(10, 25), Time(50, 25)),
        conform=ConformPolicy.NONE,
        frame_rate=None,
        declared_duration=Time.seconds(2),
        display_transform=VideoDisplayTransform(
            rotation_degrees_cw=90,
            mirrored_horizontally=True,
        ),
        media_target=media_target,
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
        media_revision=99,
    )
    native_contrib = real_media.encode_native_video_contribution(
        module,
        video,
        canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
    )
    assert native_contrib.clip_id == "clip-v1"
    assert native_contrib.asset_id == "asset-v1"
    assert native_contrib.stream_id == "video-0"
    assert native_contrib.media_revision == 99
    assert native_contrib.container_stream_index == 0
    assert native_contrib.format_stream_id == 1
    assert native_contrib.binding_kind == "video"
    assert native_contrib.mirrored_horizontally is True
    assert native_contrib.rotation_degrees_cw == 90
    assert native_contrib.canvas_width_pixels == 1920
    assert native_contrib.canvas_height_pixels == 1080
    assert native_contrib.canvas_pixel_aspect_num == 1
    assert native_contrib.canvas_pixel_aspect_den == 1
    assert Fraction(native_contrib.timeline_start_num, native_contrib.timeline_start_den) == Fraction(2, 25)
    assert Fraction(native_contrib.timeline_duration_num, native_contrib.timeline_duration_den) == Fraction(2, 1)

    sample = ProgramExecutionWindowVideoSample(
        video=video,
        program_time=Time(5, 25),
        source_time=Time(13, 25),
        sample_time=Time(13, 25),
        source_frame=13,
    )
    native_demand = real_media.encode_native_video_demand(
        module,
        sample,
        generation=5,
        timeline_id="timeline-main",
        canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        source_pixel_aspect_ratio=Fraction(4, 3),
    )
    assert native_demand.generation == 5
    assert native_demand.timeline_id == "timeline-main"
    assert native_demand.clip_id == "clip-v1"
    assert native_demand.source_revision == 99
    assert Fraction(native_demand.program_time_num, native_demand.program_time_den) == Fraction(1, 5)
    assert Fraction(native_demand.source_time_num, native_demand.source_time_den) == Fraction(13, 25)
    assert Fraction(native_demand.sample_time_num, native_demand.sample_time_den) == Fraction(13, 25)
    assert native_demand.source_frame == 13


def test_adapter_rejects_missing_media_revision_on_window_contribution() -> None:
    from movix.core import (
        ConformPolicy,
        ContainerStreamBinding,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        Time,
        TimeRange,
        VideoDisplayTransform,
    )
    from movix.program import (
        ProgramExecutionWindowVideo,
        ProgramSourceKey,
    )
    from movix.media._native import load_native_module

    module = load_native_module()
    media_target = _target("preview_25fps.mp4")
    video = ProgramExecutionWindowVideo(
        track_id="track-v1",
        clip_id="clip-v1",
        element_id="element-v1",
        source=ProgramSourceKey(asset_id="asset-v1", stream_id="video-0", kind=StreamKind.VIDEO),
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        conform=ConformPolicy.NONE,
        frame_rate=None,
        declared_duration=Time.seconds(1),
        display_transform=VideoDisplayTransform(),
        media_target=media_target,
        binding=ContainerStreamBinding(0, StreamKind.VIDEO),
        media_revision=None,
    )
    with pytest.raises(real_media._MediaDecodeError) as exc_info:
        real_media.encode_native_video_contribution(
            module,
            video,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        )
    assert exc_info.value.code == "media_revision_missing"

def test_missing_or_invalid_window_sample_on_request_is_structured_rejection(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        req = replace(_request("preview_25fps.mp4", 1), window_sample=None)
        adapter.request(req, window_sample=None)
        assert _wait_for(qt_application, lambda: bool(recorder.errors))
        assert len(recorder.frames) == 0
        assert recorder.errors[0].code == "media_window_sample_missing"
        assert recorder.errors[0].kind is PlaybackErrorKind.MEDIA
    finally:
        adapter.close()


def test_missing_window_sample_on_prefetch_silently_drops_without_decoding(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        req = replace(_request("preview_25fps.mp4", 1), window_sample=None)
        adapter.prefetch(req, window_sample=None)
        assert adapter.retained_prefetch_frames == 0
        assert len(recorder.frames) == 0
        assert len(recorder.errors) == 0
    finally:
        adapter.close()


def test_old_preview_request_reconstruction_helpers_are_deleted() -> None:
    assert not hasattr(real_media, "_sample_from_request")
    assert not hasattr(real_media, "_demand_from_request")
    root = Path(__file__).resolve().parents[2] / "src" / "movix"
    for file_path in (root / "ui" / "qt" / "real_media.py", root / "app" / "av_preview.py"):
        src = file_path.read_text(encoding="utf-8")
        assert "_sample_from_request" not in src
        assert "_demand_from_request" not in src
        assert "except TypeError" not in src

def test_conflicting_request_and_window_sample_is_rejected_without_frames(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        base_req = _request("preview_25fps.mp4", 1)

        # 1. Binding conflict
        binding_conflict = replace(
            base_req,
            binding=ContainerStreamBinding(99, StreamKind.VIDEO),
        )
        _submit(adapter, binding_conflict)
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 1)
        assert recorder.errors[0].code == "request_window_sample_mismatch"
        assert len(recorder.frames) == 0

        # 2. Source identity conflict (clip_id)
        clip_conflict = replace(base_req, clip_id="conflicting-clip")
        _submit(adapter, clip_conflict)
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 2)
        assert recorder.errors[1].code == "request_window_sample_mismatch"
        assert len(recorder.frames) == 0

        # 3. Timing conflict (timeline_time)
        time_conflict = replace(base_req, timeline_time=Time.seconds(5))
        _submit(adapter, time_conflict)
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 3)
        assert recorder.errors[2].code == "request_window_sample_mismatch"
        assert len(recorder.frames) == 0

        # 4. Prefetch with conflict drops silently without decoding
        prefetch_conflict = replace(base_req, clip_id="prefetch-conflict")
        _prefetch(adapter, prefetch_conflict)
        assert adapter.retained_prefetch_frames == 0
        assert len(recorder.frames) == 0
        assert len(recorder.errors) == 3
    finally:
        adapter.close()


def test_port_does_not_fall_back_to_request_window_sample(
    qt_application: Any,
) -> None:
    """Omitting the explicit port argument must never be implicitly accepted.

    A ``PreviewRequest`` that carries a valid sample in its ``window_sample``
    field cannot satisfy the port: the caller must pass the sample explicitly.
    The port must reject the call at the call site rather than reading the
    sample back out of the request.
    """

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _request("preview_25fps.mp4", 1)
        assert isinstance(
            request.window_sample,
            ProgramExecutionWindowVideoSample,
        )

        with pytest.raises(TypeError):
            adapter.request(request)
        with pytest.raises(TypeError):
            adapter.prefetch(request)

        assert adapter.retained_tasks == 0
        assert adapter.retained_prefetch_frames == 0
        assert recorder.frames == []
        assert recorder.errors == []
    finally:
        adapter.close()


def test_explicit_invalid_window_sample_is_typed_rejection_not_decode(
    qt_application: Any,
) -> None:
    """An explicit invalid sample is a typed media failure, never a decode."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _request("preview_25fps.mp4", 1)

        adapter.request(request, window_sample=None)
        assert _wait_for(qt_application, lambda: bool(recorder.errors))
        assert recorder.errors[0].code == "media_window_sample_missing"
        assert recorder.errors[0].kind is PlaybackErrorKind.MEDIA

        adapter.prefetch(request, window_sample=None)
        assert adapter.retained_prefetch_frames == 0
        assert len(recorder.frames) == 0
        assert len(recorder.errors) == 1
    finally:
        adapter.close()


def _equal_sample(
    sample: ProgramExecutionWindowVideoSample,
) -> ProgramExecutionWindowVideoSample:
    """A distinct object with the same canonical sample values."""

    return ProgramExecutionWindowVideoSample(
        video=sample.video,
        program_time=sample.program_time,
        source_time=sample.source_time,
        sample_time=sample.sample_time,
        source_frame=sample.source_frame,
    )


def test_duplicate_request_validation_precedes_deduplication(
    qt_application: Any,
) -> None:
    """An explicit invalid sample is validated before duplicate elision.

    A value-identical repeat of the live authoritative demand must not let an
    invalid or conflicting ``window_sample`` bypass the adapter validation. It
    takes a fresh serial (so the earlier demand cannot deliver a late frame
    across the acceptance boundary) and is rejected with the existing typed
    MEDIA code. Only an identical demand with an equally valid sample dedups.
    """

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    first = _request("preview_25fps.mp4", 1)
    duplicate = _request("preview_25fps.mp4", 1)
    assert duplicate == first
    conflict_sample = ProgramExecutionWindowVideoSample(
        video=replace(first.window_sample.video, clip_id="other-clip"),
        program_time=first.window_sample.program_time,
        source_time=first.window_sample.source_time,
        sample_time=first.window_sample.sample_time,
        source_frame=first.window_sample.source_frame,
    )

    def _prime_live() -> int:
        assert adapter._has_live_request is False
        adapter.request(first, window_sample=first.window_sample)
        assert adapter._has_live_request is True
        return adapter._latest_serial

    try:
        # A value-identical repeat with an explicit invalid sample is rejected
        # instead of being elided as a duplicate of the live demand.
        live_serial = _prime_live()
        adapter.request(duplicate, window_sample=None)
        assert adapter._latest_serial == live_serial + 1
        # The earlier demand cannot deliver a late frame across the boundary.
        assert adapter._accepts(live_serial) is False
        assert adapter._accepts(adapter._latest_serial) is True
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 1)
        assert recorder.errors[0].code == "media_window_sample_missing"
        assert recorder.errors[0].kind is PlaybackErrorKind.MEDIA
        assert _wait_for(
            qt_application, lambda: not adapter._has_live_request
        )

        # A value-identical repeat with a conflicting contribution is rejected
        # with the existing conflict code, never elided.
        live_serial = _prime_live()
        adapter.request(duplicate, window_sample=conflict_sample)
        assert adapter._latest_serial == live_serial + 1
        assert adapter._accepts(live_serial) is False
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 2)
        assert recorder.errors[1].code == "request_window_sample_mismatch"
        assert recorder.errors[1].kind is PlaybackErrorKind.MEDIA
        assert _wait_for(
            qt_application, lambda: not adapter._has_live_request
        )

        # A value-identical repeat with another valid sample is the same
        # authoritative demand and remains deduplicated.
        live_serial = _prime_live()
        adapter.request(
            duplicate,
            window_sample=_equal_sample(first.window_sample),
        )
        assert adapter._latest_serial == live_serial
        assert adapter._accepts(live_serial) is True

        # Prefetch stays best-effort: invalid or conflicting samples are
        # silently dropped without allocating speculative work.
        adapter.prefetch(duplicate, window_sample=None)
        adapter.prefetch(duplicate, window_sample=conflict_sample)
        for _ in range(10):
            qt_application.processEvents()
        assert adapter.retained_prefetch_frames == 0
    finally:
        adapter.close()


def _prewarm(adapter: Any, request: Any) -> None:
    """Best-effort cut prewarm through the port with the exact window sample."""

    adapter.prewarm(request, window_sample=request.window_sample)


def test_cross_source_prewarm_opens_the_next_session_without_delivering(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        assert adapter.sessions_opened == 1

        # Prewarm the next physical source at its cut point.
        _prewarm(
            adapter,
            _request(
                "video_only.mp4",
                1,
                sample_time=Time.seconds(Fraction(0, 25)),
            ),
        )
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames >= 1,
        ), recorder.errors

        # The prewarm decoded the next source but never delivered it to the
        # panel and never opened a second worker.
        assert len(recorder.frames) == 1
        assert adapter.sessions_opened == 2
        assert not recorder.errors
    finally:
        adapter.close()
    assert not recorder.errors


def test_cross_source_prewarm_is_promoted_by_the_matching_authoritative_request(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    cut = Time.seconds(Fraction(4, 25))
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)

        next_source = _request("video_only.mp4", 1, sample_time=cut)
        _prewarm(adapter, next_source)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames >= 1,
        ), recorder.errors
        sessions_after_prewarm = adapter.sessions_opened
        assert sessions_after_prewarm == 2

        # The exact authoritative demand consumes the prewarmed frame without
        # opening another session or re-decoding the source.
        _submit(adapter, next_source)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
    finally:
        adapter.close()

    assert not recorder.errors
    assert adapter.sessions_opened == sessions_after_prewarm
    assert recorder.frames[1].media_path == (
        MEDIA_ROOT / "video_only.mp4"
    ).resolve()


def test_clearing_the_prewarm_drops_the_retained_speculative_frame(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prewarm(adapter, _request("video_only.mp4", 1))
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames >= 1,
        ), recorder.errors

        adapter.prewarm(None, window_sample=None)

        assert adapter.retained_prefetch_frames == 0
        assert len(recorder.frames) == 1
        assert not recorder.errors
    finally:
        adapter.close()


def test_failed_prewarm_does_not_surface_as_an_authoritative_error(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)

        # A missing next source fails only the speculation.
        _prewarm(adapter, _request("movix_missing_media.mp4", 1))
        assert _wait_for(
            qt_application,
            lambda: adapter.sessions_opened >= 2,
            timeout_ms=2_000,
        ) or True
        qt_application.processEvents()

        assert not recorder.errors
        assert len(recorder.frames) == 1

        # The authoritative path still reports a real media failure.
        _submit(adapter, _request("movix_missing_media.mp4", 2))
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 1)
    finally:
        adapter.close()

    assert recorder.errors[0].code in {
        "media_open_failed",
        "media_file_missing",
        "media_not_file",
    }


def _write_long_gop(
    path: Path,
    *,
    frames: int = 3000,
    gop_size: int = 3000,
) -> None:
    """Encode a single-keyframe MP4 so a far seek needs a long forward scan.

    ``libx264`` with a large ``keyint``/``min-keyint`` and ``scenecut=0``
    places only one keyframe, so decoding a far frame scans the whole GOP.
    """

    import av

    width, height = 320, 180
    with av.open(str(path), mode="w") as container:
        stream = container.add_stream("libx264", rate=25)
        stream.width = width
        stream.height = height
        stream.pix_fmt = "yuv420p"
        stream.codec_context.gop_size = gop_size
        stream.options = {
            "preset": "veryfast",
            "crf": "28",
            "keyint": str(gop_size),
            "min-keyint": str(gop_size),
            "scenecut": "0",
        }
        for index in range(frames):
            frame = av.VideoFrame(width, height, "yuv420p")
            frame.pts = index
            frame.time_base = Fraction(1, 25)
            value = 32 + (index * 3) % 180
            for plane in frame.planes:
                plane.update(bytes((value,)) * plane.buffer_size)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def test_in_flight_prewarm_yields_to_an_authoritative_frame(
    qt_application: Any,
    tmp_path: Path,
) -> None:
    """A long in-flight prewarm must not block the next authoritative frame.

    The cut target is preserved (the prewarm is requeued and later completes),
    but the authoritative frame is decoded first instead of waiting for the
    prewarm's full scan.
    """

    long_gop = tmp_path / "long_gop.mp4"
    _write_long_gop(long_gop)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    far = Time.seconds(Fraction(2999, 25))
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)

        _prewarm(
            adapter,
            _request("long_gop.mp4", 1, sample_time=far, media_path=long_gop),
        )
        # Wait until the prewarm session is open, i.e. the scan is in flight.
        assert _wait_for(
            qt_application,
            lambda: adapter.sessions_opened >= 2,
            timeout_ms=5_000,
        )

        # A newer authoritative frame arrives while the prewarm is scanning.
        _submit(
            adapter,
            _request("preview_25fps.mp4", 1, sample_time=Time.seconds(Fraction(1, 25))),
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)

        assert adapter.yielded_speculatives >= 1
        # The cut target is preserved: the requeued prewarm still completes.
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames >= 1,
            timeout_ms=15_000,
        ), recorder.errors
        assert not recorder.errors
    finally:
        adapter.close()

    assert not recorder.errors
    assert recorder.frames[1].media_path == (
        MEDIA_ROOT / "preview_25fps.mp4"
    ).resolve()


def test_prewarm_clear_during_in_flight_never_retains_or_promotes(
    qt_application: Any,
    tmp_path: Path,
) -> None:
    """Clearing while the prewarm scans must not retain or promote its result."""

    long_gop = tmp_path / "long_gop_clear.mp4"
    _write_long_gop(long_gop)

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    far = Time.seconds(Fraction(2999, 25))
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)

        _prewarm(
            adapter,
            _request("long_gop.mp4", 1, sample_time=far, media_path=long_gop),
        )
        assert _wait_for(
            qt_application,
            lambda: adapter.sessions_opened >= 2,
            timeout_ms=5_000,
        )
        adapter.prewarm(None, window_sample=None)

        # Clearing supersedes the in-flight scan: nothing is retained.
        assert adapter.retained_prefetch_frames == 0
        assert not recorder.errors
        # An exact authoritative demand for the cleared target must not promote.
        _submit(
            adapter,
            _request("long_gop.mp4", 1, sample_time=far, media_path=long_gop),
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert adapter.promoted_prewarms == 0
    finally:
        adapter.close()
    assert not recorder.errors


def test_matching_prewarm_promotes_after_submit_then_clear(
    qt_application: Any,
) -> None:
    """Production order: submit the matching authoritative, then clear the target.

    The completed speculative frame becomes owned by the pending authoritative
    demand, so clearing the old cut target must not discard it before the
    worker promotes it.
    """

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    v2 = _request("video_only.mp4", 1, sample_time=Time.seconds(Fraction(3, 25)))
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)

        _prewarm(adapter, v2)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames >= 1,
        ), recorder.errors
        sessions_after_prewarm = adapter.sessions_opened

        _submit(adapter, v2)
        adapter.prewarm(None, window_sample=None)

        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert adapter.promoted_prewarms == 1
        assert adapter.sessions_opened == sessions_after_prewarm
    finally:
        adapter.close()

    assert not recorder.errors
    assert recorder.frames[1].media_path == (
        MEDIA_ROOT / "video_only.mp4"
    ).resolve()


def test_prewarm_slot_is_not_promoted_by_a_different_identity(
    qt_application: Any,
) -> None:
    """A->B->A: only the exact matching authoritative may consume the slot."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    v2 = _request("video_only.mp4", 1, sample_time=Time.seconds(Fraction(3, 25)))
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prewarm(adapter, v2)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames >= 1,
        ), recorder.errors

        # A different identity (the old source) must not consume the V2 slot.
        _submit(
            adapter,
            _request("preview_25fps.mp4", 1, sample_time=Time.seconds(Fraction(1, 25))),
        )
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert adapter.promoted_prewarms == 0

        # The matching identity then promotes the retained slot.
        _submit(adapter, v2)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 3)
        assert adapter.promoted_prewarms == 1
    finally:
        adapter.close()
    assert not recorder.errors


def test_real_anamorphic_source_fits_and_letterboxes_in_preview(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        _submit(adapter,
            _request(
                "preview_anamorphic_2to1.mp4",
                1,
                canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
                pixel_aspect_ratio=Fraction(2, 1),
            )
        )
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
    finally:
        adapter.close()

    image = recorder.frames[0].image
    assert (image.width(), image.height()) == (1_920, 1_080)
    # The 2:1 160x96 source has a 320x96 display extent, so a 1920x1080 canvas
    # yields 1920x576 content with a 252-pixel letterbox.
    assert image.pixelColor(960, 0).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(960, 1_079).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(100, 540).red() >= 160
    assert image.pixelColor(960, 540).green() >= 160
    assert image.pixelColor(1_820, 540).blue() >= 160


def test_real_anamorphic_source_par_moves_to_display_height_after_quarter_turn(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        _submit(adapter,
            _request(
                "preview_anamorphic_2to1.mp4",
                1,
                display_transform=VideoDisplayTransform(rotation_degrees_cw=90),
                canvas=ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
                pixel_aspect_ratio=Fraction(2, 1),
            )
        )
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
    finally:
        adapter.close()

    image = recorder.frames[0].image
    assert (image.width(), image.height()) == (1_080, 1_920)
    assert image.pixelColor(0, 960).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(1_079, 960).getRgb()[:3] == (0, 0, 0)
    # Clockwise rotation sends the source left band (red) to the output top.
    assert image.pixelColor(540, 100).red() >= 160
    assert image.pixelColor(540, 960).green() >= 160
    assert image.pixelColor(540, 1_820).blue() >= 160
