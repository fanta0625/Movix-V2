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
    ClipBlendMode,
    ClipTransform,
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
from movix.ui import PreviewLayerRequest, PreviewRequest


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


def _replace_top_layer(request: PreviewRequest, **changes: Any) -> PreviewRequest:
    """Return a demand with its top layer's identity/sample replaced."""

    return replace(
        request,
        layers=(replace(request.top_layer, **changes),),
    )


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
    if window_sample is None:
        if (
            resolved_binding is not None
            and resolved_binding.kind is not StreamKind.VIDEO
        ):
            video = None
            resolved_sample = None
        else:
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
                transform=ClipTransform(),
                opacity=Fraction(1),
                blend_mode=ClipBlendMode.NORMAL,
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
    else:
        video = window_sample.video
        resolved_sample = window_sample

    if video is not None:
        track_id = video.track_id
        clip_id = video.clip_id
        element_id = video.element_id
        asset_id = video.source.asset_id
        stream_id = video.source.stream_id
        media_target = video.media_target
        layer_binding = video.binding
        layer_revision = video.media_revision or 0
        layer_display = video.display_transform
        layer_transform = video.transform
        layer_opacity = video.opacity
        layer_blend = video.blend_mode
    else:
        track_id = "test-track"
        clip_id = "test-clip"
        element_id = "test-element"
        asset_id = "test-asset"
        stream_id = "test-stream"
        media_target = target
        layer_binding = resolved_binding
        layer_revision = source_revision
        layer_display = (
            display_transform
            if display_transform is not None
            else VideoDisplayTransform()
        )
        layer_transform = ClipTransform()
        layer_opacity = Fraction(1)
        layer_blend = ClipBlendMode.NORMAL

    layer = PreviewLayerRequest(
        track_id=track_id,
        clip_id=clip_id,
        element_id=element_id,
        asset_id=asset_id,
        stream_id=stream_id,
        media_target=media_target,
        binding=layer_binding,
        source_revision=layer_revision,
        source_time=(
            resolved_sample.source_time
            if resolved_sample is not None
            else sample_time
        ),
        sample_time=(
            resolved_sample.sample_time
            if resolved_sample is not None
            else sample_time
        ),
        source_frame=(
            resolved_sample.source_frame
            if resolved_sample is not None
            else None
        ),
        display_transform=layer_display,
        transform=layer_transform,
        opacity=layer_opacity,
        blend_mode=layer_blend,
        window_sample=resolved_sample,
        source_pixel_aspect_ratio=pixel_aspect_ratio,
    )
    return PreviewRequest(
        generation=generation,
        timeline_id="test-timeline",
        timeline_time=(
            resolved_sample.program_time
            if resolved_sample is not None
            else sample_time
        ),
        canvas=resolved_canvas,
        layers=(layer,),
    )


def _submit(adapter: Any, request: PreviewRequest) -> None:
    """Submit the exact layered frame demand through the decoder port."""

    adapter.request(request)


def _prefetch(adapter: Any, request: PreviewRequest) -> None:
    """Best-effort one-frame lookahead window through the decoder port."""

    adapter.prefetch((request,))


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
        request = _request("absent.mp4", 1, media_path=missing)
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
    assert [frame.request.top_layer.sample_time for frame in recorder.frames] == [
        Time.zero(),
        other.top_layer.sample_time,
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


def test_a_late_outcome_of_a_refreshed_demand_cannot_reach_the_owner(
    qt_application: Any,
) -> None:
    """A refresh supersedes the *serial*, never the demand value.

    The replaced and the replacing request are value-identical, so only the
    serial rule can keep a late error or a late finish of the previous decode
    source from breaking the request that took over.

    The replaced serial is driven to its *own* terminal outcome before the
    refresh, on purpose. Its frame and its finish are two queued notifications
    of one serial, so which of them the event loop dispatches around the refresh
    is pure scheduling: once the refresh owns the adapter, a finish of the older
    serial is legally dropped, and a count of accepted terminal outcomes then
    means nothing. Refreshing only after that outcome was observed is what makes
    each of the two accepted finishes answer exactly one of the two serials.
    """

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _request("preview_25fps.mp4", 3)
        _submit(adapter, request)
        superseded = adapter._latest_serial
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        # Wait for the replaced request's own completion, not for a frame of
        # the replacing one: the raw finish is recorded after the adapter slot
        # ran, so both observations belong to the same dispatched batch.
        assert _wait_for(
            qt_application,
            lambda: len(recorder.finished) == 1
            and len(recorder.completions) == 1,
        )
        assert adapter._has_live_request is False
        assert [item.serial for item in recorder.completions] == [superseded]

        adapter.request_refreshed(request)
        current = adapter._latest_serial
        assert current == superseded + 1
        # The refresh re-established one live request, for the new serial only.
        assert adapter._has_live_request is True
        assert adapter._accepts(current) is True
        assert adapter._accepts(superseded) is False

        # The replaced serial reports a failure and a finish that arrive late.
        adapter._signals.error_ready.emit(
            real_media._PlaybackVideoFailure(
                request=request,
                serial=superseded,
                error=real_media.PlaybackError(
                    generation=request.generation,
                    device_epoch=0,
                    kind=PlaybackErrorKind.MEDIA,
                    code="media_decode_failed",
                    message="Preview video decode failed",
                ),
            )
        )
        adapter._signals.finished.emit(
            real_media._FinishedVideoRequest(
                request=request,
                serial=superseded,
                cancelled=True,
            )
        )
        # Both late notifications really reached the bridge: the injected
        # finish is recorded at the raw signal boundary, one dispatch behind the
        # adapter slot. Both were then rejected by the serial rule.
        assert [
            (item.serial, item.cancelled) for item in recorder.completions
        ] == [(superseded, False), (superseded, True)]
        assert recorder.errors == []
        # The late finish did not end the request that replaced it.
        assert adapter._has_live_request is True

        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        # The replacing serial answers with its own frame and its own terminal
        # outcome, so exactly two accepted finishes answer the two serials.
        assert _wait_for(qt_application, lambda: len(recorder.finished) == 2)
        for _ in range(10):
            qt_application.processEvents()
        assert adapter._has_live_request is False
    finally:
        adapter.close()

    assert recorder.errors == []
    # Both accepted frames answer the same demand value; the late outcome of the
    # superseded serial contributed nothing.
    assert [frame.request for frame in recorder.frames] == [request, request]
    assert len(recorder.finished) == 2
    # One terminal outcome per serial: the replaced one before the refresh, the
    # injected late duplicate, then the replacing one. No accepted finish and no
    # published error came from the replaced serial after it ended.
    assert [item.serial for item in recorder.completions] == [
        superseded,
        superseded,
        current,
    ]


def test_completed_demands_leave_no_request_identity_behind(
    qt_application: Any,
) -> None:
    """Every terminal outcome releases its bounded request identity and lease.

    The bridge keeps at most ``_MAX_RETAINED_REQUESTS`` request identities,
    decode epochs and interactive leases. Each demand below is answered inline
    from a completed lookahead slot, which is the path that must release the
    identity itself instead of waiting for a queued completion delivery.
    """

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        for index in range(12):
            request = _request(
                "preview_25fps.mp4",
                1,
                sample_time=Time(index, 25),
            )
            _prefetch(adapter, request)
            assert _wait_for(
                qt_application,
                lambda: adapter.retained_prefetch_frames >= 1,
            )
            _submit(adapter, request)
            expected = index + 1
            assert _wait_for(
                qt_application,
                lambda wanted=expected: len(recorder.frames) >= wanted,
            )
        assert len(recorder.frames) == 12
        assert not recorder.errors
        assert _wait_for(
            qt_application,
            lambda: not adapter._has_live_request,
        )
        assert (
            len(adapter._thread._requests)
            <= real_media._MAX_RETAINED_REQUESTS
        )
        assert (
            len(adapter._thread._request_epochs)
            <= real_media._MAX_RETAINED_REQUESTS
        )
        assert len(adapter._thread._leases) <= real_media._MAX_RETAINED_REQUESTS
    finally:
        adapter.close()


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
    """A newer lookahead demand invalidates the completed slot it replaced.

    The lookahead snapshot is published to the bridge worker, so the executor
    sees the replacement after one wake-driven bridge turn rather than inside
    the publishing call.  What the test owns is the executor property: once the
    replacement target is live, the replaced target's completed frame can never
    be promoted again.
    """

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
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        )
        # The replaced target can no longer be answered by a promotion of its
        # completed private frame.
        promotions = adapter.promoted_frames
        _submit(adapter, replaced)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert adapter.promoted_frames == promotions

        _submit(adapter, replacement)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 3)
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
        transform=ClipTransform(),
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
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
        adapter.request(req)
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
        transform=ClipTransform(),
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
        media_target=media_target,
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
        media_revision=99,
    )
    sample = ProgramExecutionWindowVideoSample(
        video=video,
        program_time=Time(5, 25),
        source_time=Time(13, 25),
        sample_time=Time(13, 25),
        source_frame=13,
    )
    request = _request(
        "preview_25fps.mp4",
        5,
        window_sample=sample,
        canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        pixel_aspect_ratio=Fraction(4, 3),
    )
    native_contrib = real_media.encode_native_video_layer(
        module,
        request.top_layer,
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

    native_demand = real_media.encode_native_video_demand(module, request)
    assert native_demand.generation == 5
    assert native_demand.timeline_id == "test-timeline"
    assert native_demand.clip_id == "clip-v1"
    assert native_demand.source_revision == 99
    assert Fraction(native_demand.program_time_num, native_demand.program_time_den) == Fraction(1, 5)
    assert Fraction(native_demand.layers[0].source_time_num, native_demand.layers[0].source_time_den) == Fraction(13, 25)
    assert Fraction(native_demand.layers[0].sample_time_num, native_demand.layers[0].sample_time_den) == Fraction(13, 25)
    assert native_demand.layers[0].source_frame == 13


def test_adapter_rejects_missing_media_revision_on_window_contribution() -> None:
    request = _request("preview_25fps.mp4", 1)
    with pytest.raises(ValueError):
        replace(request.top_layer, source_revision=None)


def test_missing_or_invalid_window_sample_on_request_is_structured_rejection(
    qt_application: Any,
) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        req = _replace_top_layer(
            _request("preview_25fps.mp4", 1),
            window_sample=None,
        )
        adapter.request(req)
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
        req = _replace_top_layer(
            _request("preview_25fps.mp4", 1),
            window_sample=None,
        )
        adapter.prefetch((req,))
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
        binding_conflict = _replace_top_layer(
            base_req,
            binding=ContainerStreamBinding(99, StreamKind.VIDEO),
        )
        _submit(adapter, binding_conflict)
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 1)
        assert recorder.errors[0].code == "request_window_sample_mismatch"
        assert len(recorder.frames) == 0

        # 2. Source identity conflict (clip_id)
        clip_conflict = _replace_top_layer(base_req, clip_id="conflicting-clip")
        _submit(adapter, clip_conflict)
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 2)
        assert recorder.errors[1].code == "request_window_sample_mismatch"
        assert len(recorder.frames) == 0

        # 3. Sample timing conflict (source_time)
        time_conflict = _replace_top_layer(base_req, source_time=Time.seconds(5))
        _submit(adapter, time_conflict)
        assert _wait_for(qt_application, lambda: len(recorder.errors) == 3)
        assert recorder.errors[2].code == "request_window_sample_mismatch"
        assert len(recorder.frames) == 0

        # 4. Prefetch with conflict drops silently without decoding
        prefetch_conflict = _replace_top_layer(base_req, clip_id="prefetch-conflict")
        _prefetch(adapter, prefetch_conflict)
        assert adapter.retained_prefetch_frames == 0
        assert len(recorder.frames) == 0
        assert len(recorder.errors) == 3
    finally:
        adapter.close()


def test_port_has_no_separate_window_sample_argument(
    qt_application: Any,
) -> None:
    """The decoder port takes only the layered demand, never a sample argument."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _request("preview_25fps.mp4", 1)
        sample = request.top_layer.window_sample
        assert isinstance(sample, ProgramExecutionWindowVideoSample)

        with pytest.raises(TypeError):
            adapter.request(request, window_sample=sample)
        with pytest.raises(TypeError):
            adapter.prefetch((request,), window_sample=sample)

        assert adapter.retained_tasks == 0
        assert adapter.retained_prefetch_frames == 0
        assert recorder.frames == []
        assert recorder.errors == []
    finally:
        adapter.close()


def test_explicit_invalid_window_sample_is_typed_rejection_not_decode(
    qt_application: Any,
) -> None:
    """An invalid layer sample is a typed media failure, never a decode."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _replace_top_layer(
            _request("preview_25fps.mp4", 1),
            window_sample=None,
        )

        adapter.request(request)
        assert _wait_for(qt_application, lambda: bool(recorder.errors))
        assert recorder.errors[0].code == "media_window_sample_missing"
        assert recorder.errors[0].kind is PlaybackErrorKind.MEDIA

        adapter.prefetch((request,))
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
    """An invalid or conflicting layer sample is validated before dedup.

    A value-identical repeat of the live authoritative demand must not let an
    invalid or conflicting layer sample bypass the adapter validation. It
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
    invalid = _replace_top_layer(duplicate, window_sample=None)
    conflict = _replace_top_layer(duplicate, clip_id="other-clip")
    valid_again = _replace_top_layer(
        duplicate,
        window_sample=_equal_sample(first.top_layer.window_sample),
    )

    def _prime_live() -> int:
        assert adapter._has_live_request is False
        adapter.request(first)
        assert adapter._has_live_request is True
        return adapter._latest_serial

    try:
        # A value-identical repeat with an invalid layer sample is rejected
        # instead of being elided as a duplicate of the live demand.
        live_serial = _prime_live()
        adapter.request(invalid)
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
        adapter.request(conflict)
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
        adapter.request(valid_again)
        assert adapter._latest_serial == live_serial
        assert adapter._accepts(live_serial) is True

        # Prefetch stays best-effort: invalid or conflicting samples are
        # silently dropped without allocating speculative work.
        adapter.prefetch((invalid,))
        adapter.prefetch((conflict,))
        for _ in range(10):
            qt_application.processEvents()
        assert adapter.retained_prefetch_frames == 0
    finally:
        adapter.close()


def _prewarm(adapter: Any, request: Any) -> None:
    """Best-effort cut prewarm through the decoder port."""

    adapter.prewarm(request)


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

        adapter.prewarm(None)

        # Clearing is published to the bridge worker: the executor drops the
        # retained speculative frame on the next wake-driven turn.
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 0,
        )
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
        adapter.prewarm(None)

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

    The completed exact frame and completion are delivered inside submit, not
    after an event-loop turn. Clearing the old target cannot discard the frame
    or leave an in-flight request waiting for a duplicate worker completion.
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

        assert len(recorder.finished) == 1
        _submit(adapter, v2)
        assert len(recorder.frames) == 2
        assert len(recorder.finished) == 2
        assert not adapter._has_live_request
        adapter.prewarm(None)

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


def test_real_anamorphic_source_keeps_original_display_size_centered(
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
    # Identity ClipTransform keeps the 2:1 160x96 source at its 320x96 display
    # extent, centered on the 1920x1080 canvas (no auto-fit scaling).
    assert image.pixelColor(960, 0).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(960, 1_079).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(100, 540).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(1_820, 540).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(850, 540).red() >= 160
    assert image.pixelColor(960, 540).green() >= 160
    assert image.pixelColor(1_070, 540).blue() >= 160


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
    assert image.pixelColor(540, 100).getRgb()[:3] == (0, 0, 0)
    assert image.pixelColor(540, 1_820).getRgb()[:3] == (0, 0, 0)
    # Clockwise rotation sends the source left band (red) to the output top.
    assert image.pixelColor(540, 850).red() >= 160
    assert image.pixelColor(540, 960).green() >= 160
    assert image.pixelColor(540, 1_070).blue() >= 160

# ---------------------------------------------------------------------------
# Demand submission boundary: the desktop thread publishes an immutable
# snapshot, the bridge thread resolves/encodes/submits it, and the encoded
# value of a speculative demand answers the exact Program demand it prepared.
# ---------------------------------------------------------------------------


class _EncodeRecorder:
    """Records every native demand encode and the thread that ran it."""

    def __init__(self) -> None:
        import threading

        self.caller = threading.get_ident()
        self.threads: list[int] = []
        self.count = 0
        self._original = real_media.encode_native_video_demand

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        import threading

        self.count += 1
        self.threads.append(threading.get_ident())
        return self._original(*args, **kwargs)

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(real_media, "encode_native_video_demand", self)

    @property
    def off_caller(self) -> int:
        return sum(1 for value in self.threads if value != self.caller)


def test_the_caller_never_resolves_or_encodes_a_video_demand(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The publishing thread only hands over an immutable request snapshot."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    encodes = _EncodeRecorder()
    encodes.install(monkeypatch)
    try:
        _submit(adapter, _request("preview_25fps.mp4", 1))
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prefetch(
            adapter,
            _request(
                "preview_25fps.mp4",
                1,
                sample_time=Time.seconds(Fraction(1, 25)),
            ),
        )
        assert _wait_for(qt_application, lambda: encodes.count == 2)
    finally:
        adapter.close()

    # Both demands were resolved, encoded and submitted by the bridge thread;
    # the thread that publishes never runs an encode.
    assert encodes.count == 2
    assert encodes.off_caller == 2
    assert not recorder.errors


def test_a_prepared_lookahead_answers_its_exact_demand_without_a_new_encode(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One frame costs one encode: the lookahead's native value is reused."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    encodes = _EncodeRecorder()
    encodes.install(monkeypatch)
    first = _request("preview_25fps.mp4", 1)
    second = _request(
        "preview_25fps.mp4", 1, sample_time=Time.seconds(Fraction(1, 25))
    )
    try:
        _submit(adapter, first)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prefetch(adapter, second)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        ), recorder.errors
        encoded = encodes.count

        _submit(adapter, second)
        # The exact prepared demand is promoted inside this call: no new
        # encode and no event-loop turn of LOADING before the frame.
        assert len(recorder.frames) == 2
        assert recorder.frames[1].request == second
        assert encodes.count == encoded
    finally:
        adapter.close()

    assert not recorder.errors


def test_a_different_identity_never_reuses_a_prepared_encoding(
    qt_application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The whole demand identity decides reuse, not the frame number."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    encodes = _EncodeRecorder()
    encodes.install(monkeypatch)
    first = _request("preview_25fps.mp4", 1)
    prepared = _request(
        "preview_25fps.mp4", 1, sample_time=Time.seconds(Fraction(1, 25))
    )
    # Same frame and source: only the derived preview tier differs.
    other_tier = replace(prepared, raster_scale=Fraction(1, 2))
    try:
        _submit(adapter, first)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        _prefetch(adapter, prepared)
        assert _wait_for(
            qt_application,
            lambda: adapter.retained_prefetch_frames == 1,
        ), recorder.errors
        encoded = encodes.count

        _submit(adapter, other_tier)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
    finally:
        adapter.close()

    assert encodes.count == encoded + 1
    assert recorder.frames[1].request.raster_scale == Fraction(1, 2)
    assert not recorder.errors


def test_a_changed_decode_source_epoch_drops_the_prepared_encoding(
    qt_application: Any,
) -> None:
    """A proxy decision change must never hand over the old native value."""

    class _Resolver:
        def __init__(self) -> None:
            self.epoch = 0

    thread = real_media._PreviewVideoDecodeThread(
        real_media._VideoDecodeSignals(), Time(1, 1), parent=qt_application
    )
    resolver = _Resolver()
    thread._decode_source_resolver = resolver
    request = ("snapshot", 1)
    try:
        thread._prepared["lookahead"] = [(request, 0, object(), ())]
        assert thread._take_prepared(request) is not None
        thread._prepared["lookahead"] = [(request, 0, object(), ())]
        resolver.epoch = 3
        assert thread._take_prepared(request) is None
        assert thread._prepared == {}
    finally:
        thread._release_all_leases()
        thread.request_close()


def test_the_snapshot_mailbox_is_bounded_and_latest_wins(
    qt_application: Any,
) -> None:
    """At most one pending snapshot per lane, and the newest one wins."""

    thread = real_media._PreviewVideoDecodeThread(
        real_media._VideoDecodeSignals(), Time(1, 1), parent=qt_application
    )
    try:
        for serial in range(1, 40):
            thread._publish("demand", ("request", serial), serial)
            thread._publish("lookahead", ("lookahead", serial), serial)
            thread._publish("prewarm", ("prewarm", serial), None)
        assert len(thread._pending) == 3
        assert thread._pending["demand"][1] == ("request", 39)
        assert thread._pending["lookahead"][1] == ("lookahead", 39)
        assert thread._pending["prewarm"][1] == ("prewarm", 39)
    finally:
        thread.request_close()


def test_cancel_and_close_reclaim_snapshots_and_prepared_encodings(
    qt_application: Any,
) -> None:
    """Cancel revokes published work; close owns nothing afterwards."""

    thread = real_media._PreviewVideoDecodeThread(
        real_media._VideoDecodeSignals(), Time(1, 1), parent=qt_application
    )
    thread._publish("demand", ("request", 1), 1)
    thread._publish("lookahead", ("lookahead", 1), 1)
    thread._publish("prewarm", ("prewarm", 1), None)
    thread._prepared["lookahead"] = [(("lookahead", 1), 0, object(), ())]
    thread._prepared["prewarm"] = (("prewarm", 1), 0, object(), ())

    thread.cancel(generation=2)

    assert thread._pending == {}
    assert thread._prepared == {}

    thread._publish("demand", ("request", 2), 2)
    thread._prepared["lookahead"] = (("lookahead", 2), 0, object(), ())
    thread.request_close()

    assert thread._pending == {}
    assert thread._prepared == {}
    assert thread._closed


def test_a_cancelled_generation_demand_ends_as_a_terminal_outcome(
    qt_application: Any,
) -> None:
    """A refused demand must not stay the bridge's live request forever.

    A generation that was already cancelled can never reach the executor. The
    bridge is told the demand is finished (cancelled, no frame) instead of
    keeping it live: a live request for a generation with no task would make the
    adapter swallow the next value-identical demand as a duplicate, so that
    Program frame could never be answered again.
    """

    class _Executor:
        def __init__(self) -> None:
            self.submitted: list[int] = []

        def submit(self, demand: Any, serial: int) -> None:
            self.submitted.append(serial)
            return None

    signals = real_media._VideoDecodeSignals()
    thread = real_media._PreviewVideoDecodeThread(
        signals, Time(1, 1), parent=qt_application
    )
    completions: list[Any] = []
    signals.finished.connect(completions.append)
    executor = _Executor()
    request = _request("preview_25fps.mp4", 1)
    try:
        # The exact race: the identity is retained, then the generation is
        # cancelled on the GUI thread before this worker submits it.
        assert thread._retain_request(1, request)
        thread.cancel(generation=1)
        thread._encode = lambda request: (object(), ())
        thread._submit_async(executor, request, 1)
        assert executor.submitted == []
        assert [
            (item.serial, item.cancelled) for item in completions
        ] == [(1, True)]
        # No retained identity or interactive lease may outlive the refusal.
        assert thread._requests == {}
        assert thread._leases == {}
    finally:
        thread.request_close()


def test_a_refused_demand_does_not_swallow_the_next_demand(
    qt_application: Any,
) -> None:
    """After a cancel, an identical demand ends and a live one still decodes."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    request = _request("preview_25fps.mp4", 1)
    try:
        _submit(adapter, request)
        adapter.cancel(generation=1)
        assert _wait_for(
            qt_application,
            lambda: not adapter._has_live_request,
            timeout_ms=1_000,
        )
        # The same value of the cancelled generation is refused, and the bridge
        # must end it instead of claiming it is live work.
        _submit(adapter, request)
        assert _wait_for(
            qt_application,
            lambda: not adapter._has_live_request,
            timeout_ms=1_000,
        )
        assert not recorder.errors
        # A live generation is still decoded for the very same Program demand.
        before = len(recorder.frames)
        _submit(adapter, replace(request, generation=2))
        assert _wait_for(
            qt_application,
            lambda: len(recorder.frames) == before + 1,
        )
    finally:
        adapter.close()


def test_a_superseded_published_demand_is_never_submitted(
    qt_application: Any,
) -> None:
    """A snapshot the caller already replaced must not reach the executor."""

    class _Executor:
        def __init__(self) -> None:
            self.submitted: list[int] = []

        def submit(self, demand: Any, serial: int) -> None:
            self.submitted.append(serial)
            return None

    thread = real_media._PreviewVideoDecodeThread(
        real_media._VideoDecodeSignals(), Time(1, 1), parent=qt_application
    )
    executor = _Executor()
    first = _request("preview_25fps.mp4", 1)
    second = _request(
        "preview_25fps.mp4", 1, sample_time=Time.seconds(Fraction(1, 25))
    )
    try:
        thread._retain_request(1, first)
        thread._retain_request(2, second)
        # Serial 1 is published while serial 2 is already authoritative: the
        # reader drops it instead of submitting a revoked demand.
        thread._publish("demand", first, 1)
        thread._drain_pending(executor)
        assert executor.submitted == []

        thread._publish("demand", second, 2)
        thread._drain_pending(executor)
        assert executor.submitted == [2]
    finally:
        thread.request_close()
