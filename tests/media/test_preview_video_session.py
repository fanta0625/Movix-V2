"""Domain contract tests for the persistent Preview video decode session."""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path

import pytest

from movix.core import (
    ContainerStreamBinding,
    StreamKind,
    Time,
)
from movix.media import (
    DecodedVideoFrame,
    MediaError,
    PreviewVideoCancelToken,
    PreviewVideoDecodeCancelled,
    PreviewVideoSource,
    open_preview_video_session,
)


PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
NATIVE_AVAILABLE = importlib.util.find_spec("movix._native") is not None
pytestmark = [
    pytest.mark.skipif(
        not NATIVE_AVAILABLE,
        reason="native session is not built; run tools/native/build_native.py",
    ),
    pytest.mark.skipif(
        not PYAV_AVAILABLE,
        reason='PyAV is not installed; run python -m pip install -e ".[media]"',
    ),
]
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _video_binding(
    index: int = 0,
    *,
    format_stream_id: int | None = None,
) -> ContainerStreamBinding:
    return ContainerStreamBinding(index, StreamKind.VIDEO, format_stream_id)


def _source(
    name: str,
    index: int = 0,
    *,
    format_stream_id: int | None = None,
) -> PreviewVideoSource:
    return PreviewVideoSource(
        MEDIA_ROOT / name,
        _video_binding(index, format_stream_id=format_stream_id),
    )


def _time(value: Fraction | int) -> Time:
    return Time.seconds(value if isinstance(value, Fraction) else Fraction(value))


def _at(
    session,
    source_time: Time,
    *,
    generation: int = 1,
    cancelled=None,
):
    return session.decode_at(
        source_time,
        generation=generation,
        cancelled=cancelled,
    )


def test_sequential_frames_reuse_one_session_without_reopening() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        selected = [
            _at(session, _time(Fraction(index, 25))).presentation_time
            for index in range(10)
        ]
    finally:
        session.close()

    assert selected == [
        Time.seconds(Fraction(index, 25)) for index in range(10)
    ]
    # Exactly one explicit seek/flush at the start; nine frames continue
    # sequentially without reopening the container.
    assert session.seek_count == 1
    assert session.decoded_frame_count == 10


def test_repeated_target_reuses_result_without_extra_work() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        first = _at(session, _time(Fraction(5, 25)))
        seeks = session.seek_count
        decoded = session.decoded_frame_count
        second = _at(session, _time(Fraction(5, 25)))
    finally:
        session.close()

    assert first is second
    assert session.seek_count == seeks
    assert session.decoded_frame_count == decoded


def test_generation_change_invalidates_cursor_and_repeat_cache() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        first = _at(session, _time(Fraction(5, 25)), generation=1)
        seeks = session.seek_count
        cached = _at(session, _time(Fraction(5, 25)), generation=1)
        assert cached is first
        assert session.seek_count == seeks

        refreshed = _at(session, _time(Fraction(5, 25)), generation=2)
    finally:
        session.close()

    assert refreshed.presentation_time == Time.seconds(Fraction(5, 25))
    # A discontinuous generation must not reuse the previous sequential state.
    assert session.seek_count == seeks + 1


def test_backward_target_forces_bounded_seek_not_history_replay() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        _at(session, _time(Fraction(20, 25)))
        backward = _at(session, _time(Fraction(4, 25)))
    finally:
        session.close()

    assert backward.presentation_time == Time.seconds(Fraction(4, 25))
    assert session.seek_count == 2


def test_within_forward_window_continues_without_seek() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        _at(session, Time.zero())
        _at(session, Time.seconds(Fraction(1, 2)))
    finally:
        session.close()

    assert session.seek_count == 1


def test_far_forward_target_seeks_instead_of_unbounded_scan() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        _at(session, Time.zero())
        far = _at(session, Time.seconds(Fraction(9, 5)))
    finally:
        session.close()

    assert far.presentation_time == Time.seconds(Fraction(9, 5))
    assert session.seek_count == 2
    # The far target never keeps decoding forward past the requested frame, so
    # the whole two-second timeline is not scanned from the current position.
    assert session.decoded_frame_count < 50


@pytest.mark.parametrize(
    ("target", "expected"),
    (
        (Fraction(0), Fraction(0)),
        (Fraction(1, 60), Fraction(0)),
        (Fraction(1, 30), Fraction(1, 30)),
        (Fraction(1, 6), Fraction(1, 10)),
        (Fraction(1, 5), Fraction(1, 5)),
        (Fraction(45, 100), Fraction(1, 3)),
        (Fraction(1, 2), Fraction(1, 2)),
    ),
)
def test_vfr_exact_selection_matches_physical_pts(
    target: Fraction,
    expected: Fraction,
) -> None:
    session = open_preview_video_session(_source("video_vfr.mp4"))
    try:
        frame = _at(session, _time(target))
    finally:
        session.close()

    assert frame.presentation_time == Time.seconds(expected)


def test_nonzero_first_pts_and_b_frames_select_exactly(tmp_path: Path) -> None:
    import av

    media = tmp_path / "offset_b_frames.mp4"
    container = av.open(str(media), mode="w")
    stream = container.add_stream("libx264", rate=25)
    stream.width = 64
    stream.height = 48
    stream.pix_fmt = "yuv420p"
    stream.codec_context.gop_size = 20
    stream.codec_context.max_b_frames = 2
    stream.options = {"preset": "veryfast", "crf": "23"}
    time_base = Fraction(1, 12_800)
    start_timestamp = 12_800  # one second of nonzero first video PTS
    try:
        for index in range(25):
            frame = av.VideoFrame(64, 48, "yuv420p")
            frame.pts = start_timestamp + index * 512
            frame.time_base = time_base
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    finally:
        container.close()

    probe = av.open(str(media))
    probe_stream = probe.streams.video[0]
    try:
        assert probe_stream.start_time == start_timestamp
    finally:
        probe.close()

    session = open_preview_video_session(
        PreviewVideoSource(media, _video_binding())
    )
    try:
        first = _at(session, Time.zero())
        second = _at(session, _time(Fraction(1, 25)))
        third = _at(session, _time(Fraction(2, 25)))
        seeks = session.seek_count
    finally:
        session.close()

    assert first.presentation_time == Time.zero()
    assert second.presentation_time == Time.seconds(Fraction(1, 25))
    assert third.presentation_time == Time.seconds(Fraction(2, 25))
    assert seeks == 1


def test_strict_multistream_binding_never_falls_back() -> None:
    stream_b = open_preview_video_session(
        _source("av_multistream.mp4", 2, format_stream_id=3)
    )
    try:
        frame = _at(stream_b, Time.zero())
    finally:
        stream_b.close()
    assert frame.presentation_time == Time.zero()

    stream_a = open_preview_video_session(
        _source("av_multistream.mp4", 0, format_stream_id=1)
    )
    try:
        frame_a = _at(stream_a, Time.zero())
    finally:
        stream_a.close()
    assert frame_a.presentation_time == Time.zero()

    with pytest.raises(MediaError) as id_mismatch:
        open_preview_video_session(
            _source("av_multistream.mp4", 2, format_stream_id=1)
        )
    assert id_mismatch.value.code == "media_binding_id_mismatch"

    with pytest.raises(MediaError) as index_missing:
        open_preview_video_session(_source("preview_25fps.mp4", 7))
    assert index_missing.value.code == "media_binding_index_missing"


def test_non_video_binding_is_rejected_before_open() -> None:
    with pytest.raises(MediaError) as raised:
        PreviewVideoSource(
            MEDIA_ROOT / "av_multistream.mp4",
            ContainerStreamBinding(1, StreamKind.AUDIO),
        )
    assert raised.value.code == "media_binding_kind_mismatch"


def test_negative_target_is_structured_failure() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        with pytest.raises(MediaError) as raised:
            _at(session, Time.seconds(-1))
    finally:
        session.close()

    assert raised.value.code == "media_time_out_of_range"


def test_cancellation_marker_is_not_a_media_failure() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        with pytest.raises(PreviewVideoDecodeCancelled):
            _at(session, Time.zero(), cancelled=lambda: True)
        # A cancelled scan aborts cooperatively and keeps the session usable.
        frame = _at(session, Time.zero())
    finally:
        session.close()

    assert frame.presentation_time == Time.zero()


def test_cancellation_after_raw_decode_skips_pixel_conversion() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    checks = 0

    def cancelled() -> bool:
        nonlocal checks
        checks += 1
        return checks >= 3

    try:
        with pytest.raises(PreviewVideoDecodeCancelled):
            _at(session, Time.zero(), cancelled=cancelled)
        # The raw frame was decoded, but cancellation was observed before the
        # RGB24 conversion ran.
        assert session._converted_frame_count == 0
        assert session.decoded_frame_count == 1
        frame = _at(session, Time.zero())
    finally:
        session.close()

    assert frame.presentation_time == Time.zero()


def test_cancellation_after_consumed_raw_frame_preserves_resume_pts() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        # Build a real cursor first so resume cannot rely on an initial seek.
        assert _at(session, Time.zero()).presentation_time == Time.zero()

        checks = 0

        def cancelled() -> bool:
            nonlocal checks
            checks += 1
            return checks >= 3

        with pytest.raises(PreviewVideoDecodeCancelled):
            _at(session, _time(Fraction(1, 25)), cancelled=cancelled)

        resumed = _at(session, _time(Fraction(1, 25)))
    finally:
        session.close()

    # The raw 1/25 frame was consumed before cancellation; resuming must return
    # it, not the older 0 s cursor frame.
    assert resumed.presentation_time == Time.seconds(Fraction(1, 25))


def test_close_is_idempotent_and_blocks_later_decode() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    session.close()
    session.close()
    assert session.closed is True

    with pytest.raises(MediaError) as raised:
        _at(session, Time.zero())
    assert raised.value.code == "media_session_closed"


def test_missing_and_non_file_targets_are_structured_failures(
    tmp_path: Path,
) -> None:
    with pytest.raises(MediaError) as missing:
        open_preview_video_session(
            PreviewVideoSource(tmp_path / "absent.mp4", _video_binding())
        )
    assert missing.value.code == "media_file_missing"

    with pytest.raises(MediaError) as not_file:
        open_preview_video_session(
            PreviewVideoSource(tmp_path, _video_binding())
        )
    assert not_file.value.code == "media_not_file"


def test_invalid_forward_window_is_rejected() -> None:
    for value in (Time.zero(), Time.seconds(-1)):
        with pytest.raises(ValueError):
            open_preview_video_session(
                _source("preview_25fps.mp4"),
                forward_window=value,
            )


def test_decoded_frame_payload_matches_rgb24_dimensions() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        frame = _at(session, Time.zero())
    finally:
        session.close()

    assert isinstance(frame, DecodedVideoFrame)
    assert (frame.width, frame.height) == (160, 96)
    assert frame.line_size == 480
    assert len(frame.payload) >= frame.line_size * frame.height


def test_same_source_sequential_lookahead_retains_one_forward_frame() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        selected = []
        for index in range(12):
            frame = _at(session, _time(Fraction(index, 25)))
            selected.append(frame.presentation_time)
            # Cursor plus at most one undecoded forward frame.
            assert session.retained_raw_frame_count <= 2
        seeks = session.seek_count
    finally:
        session.close()

    assert selected == [
        Time.seconds(Fraction(index, 25)) for index in range(12)
    ]
    # One initial seek; every later frame is reached by bounded forward decode.
    assert seeks == 1


def test_target_between_frames_keeps_lookahead_bounded() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        _at(session, Time.zero())
        assert session.retained_raw_frame_count <= 2
        _at(session, _time(Fraction(1, 50)))
        assert session.retained_raw_frame_count <= 2
        _at(session, _time(Fraction(1, 25)))
        assert session.retained_raw_frame_count <= 2
    finally:
        session.close()


def test_decode_past_last_frame_returns_last_with_bounded_retention() -> None:
    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        last = _at(session, _time(Fraction(49, 25)))
        past = _at(session, Time.seconds(2))
        retained = session.retained_raw_frame_count
    finally:
        session.close()

    assert last.presentation_time == Time.seconds(Fraction(49, 25))
    assert past.presentation_time == Time.seconds(Fraction(49, 25))
    assert retained <= 2


def test_native_module_is_importable() -> None:
    import movix._native as native

    assert hasattr(native, "NativeVideoSourceSession")
    assert hasattr(native, "NativeMediaError")
    assert hasattr(native, "NativeDecodeCancelled")
    assert hasattr(native, "NativeExecutionWindowVideo")
    assert hasattr(native, "NativeVideoDemand")
    assert hasattr(native, "NativeVideoExecutor")


def test_native_execution_window_video_and_demand_pure_value_port() -> None:
    from fractions import Fraction

    import movix._native as native

    video = native.NativeExecutionWindowVideo(
        clip_id="clip-v1",
        asset_id="asset-1",
        stream_id="video-0",
        media_path="/media/video.mp4",
        container_stream_index=0,
        binding_kind="video",
        media_revision=7,
        canvas_width_pixels=1920,
        canvas_height_pixels=1080,
        canvas_pixel_aspect_num=1,
        canvas_pixel_aspect_den=1,
        format_stream_id=1,
        mirrored_horizontally=True,
        rotation_degrees_cw=90,
        position_x_num=-3,
        position_x_den=2,
        position_y_num=5,
        position_y_den=4,
        scale_num=3,
        scale_den=2,
        clip_rotation_num=45,
        clip_rotation_den=2,
        opacity_num=1,
        opacity_den=3,
    )
    assert video.clip_id == "clip-v1"
    assert video.asset_id == "asset-1"
    assert video.stream_id == "video-0"
    assert video.media_revision == 7
    assert video.media_path == "/media/video.mp4"
    assert video.container_stream_index == 0
    assert video.format_stream_id == 1
    assert video.binding_kind == "video"
    assert video.mirrored_horizontally is True
    assert video.rotation_degrees_cw == 90
    assert video.canvas_width_pixels == 1920
    assert video.canvas_height_pixels == 1080
    assert video.canvas_pixel_aspect_num == 1
    assert video.canvas_pixel_aspect_den == 1
    assert Fraction(video.position_x_num, video.position_x_den) == Fraction(-3, 2)
    assert Fraction(video.position_y_num, video.position_y_den) == Fraction(5, 4)
    assert Fraction(video.scale_num, video.scale_den) == Fraction(3, 2)
    assert Fraction(video.clip_rotation_num, video.clip_rotation_den) == Fraction(
        45, 2
    )
    assert Fraction(video.opacity_num, video.opacity_den) == Fraction(1, 3)

    layer = native.NativeVideoLayerDemand(
        video,
        source_num=15,
        source_den=25,
        sample_num=15,
        sample_den=25,
        source_pixel_aspect_num=4,
        source_pixel_aspect_den=3,
        source_frame=15,
    )
    assert layer.video.clip_id == "clip-v1"
    assert Fraction(layer.source_time_num, layer.source_time_den) == Fraction(3, 5)
    assert Fraction(layer.sample_time_num, layer.sample_time_den) == Fraction(3, 5)
    assert layer.source_frame == 15
    assert layer.source_pixel_aspect_num == 4
    assert layer.source_pixel_aspect_den == 3

    demand = native.NativeVideoDemand(
        [layer],
        generation=3,
        timeline_id="timeline-main",
        program_num=5,
        program_den=25,
    )
    assert demand.generation == 3
    assert demand.timeline_id == "timeline-main"
    assert demand.layer_count == 1
    assert demand.video.clip_id == "clip-v1"
    assert demand.layers[0].source_frame == 15

    with pytest.raises(ValueError, match="rational denominator must be non-zero"):
        native.NativeExecutionWindowVideo(
            clip_id="c", asset_id="a", stream_id="s",
            media_path="/p", container_stream_index=0,
            binding_kind="video", media_revision=1,
            canvas_width_pixels=1920, canvas_height_pixels=1080,
            canvas_pixel_aspect_num=1, canvas_pixel_aspect_den=1,
            position_x_den=0,
        )

    with pytest.raises(ValueError, match="rotation_degrees_cw"):
        native.NativeExecutionWindowVideo(
            clip_id="c", asset_id="a", stream_id="s",
            media_path="/p", container_stream_index=0,
            binding_kind="video", media_revision=1,
            canvas_width_pixels=1920, canvas_height_pixels=1080,
            canvas_pixel_aspect_num=1, canvas_pixel_aspect_den=1,
            rotation_degrees_cw=45,
        )

    with pytest.raises(ValueError, match="clip scale must be positive"):
        native.NativeExecutionWindowVideo(
            clip_id="c", asset_id="a", stream_id="s",
            media_path="/p", container_stream_index=0,
            binding_kind="video", media_revision=1,
            canvas_width_pixels=1920, canvas_height_pixels=1080,
            canvas_pixel_aspect_num=1, canvas_pixel_aspect_den=1,
            scale_num=0,
        )

    with pytest.raises(ValueError, match="clip opacity must be within"):
        native.NativeExecutionWindowVideo(
            clip_id="c", asset_id="a", stream_id="s",
            media_path="/p", container_stream_index=0,
            binding_kind="video", media_revision=1,
            canvas_width_pixels=1920, canvas_height_pixels=1080,
            canvas_pixel_aspect_num=1, canvas_pixel_aspect_den=1,
            opacity_num=2, opacity_den=1,
        )

    with pytest.raises(ValueError, match="at least one layer"):
        native.NativeVideoDemand(
            [], generation=1, timeline_id="t", program_num=0, program_den=1
        )


def test_missing_native_module_is_a_typed_media_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media._native as loader

    monkeypatch.setattr(loader, "_LOADED_MODULE", None)

    def _fail(name: str, *args: object, **kwargs: object) -> object:
        raise ImportError("no native module")

    monkeypatch.setattr(loader, "import_module", _fail)

    with pytest.raises(MediaError) as raised:
        loader.load_native_module()

    assert raised.value.code == "media_dependency_missing"

    # The loader must recover once the module becomes importable again.
    monkeypatch.undo()
    assert loader.load_native_module() is not None


def test_cancel_during_real_native_seek_keeps_exact_resume_pts() -> None:
    """A cancel observed after a real native seek still resumes at exact PTS."""

    session = open_preview_video_session(_source("preview_25fps.mp4"))
    checks = 0

    def cancelled() -> bool:
        nonlocal checks
        checks += 1
        return checks >= 2

    try:
        with pytest.raises(PreviewVideoDecodeCancelled):
            _at(session, _time(Fraction(1, 25)), cancelled=cancelled)
        # The real FFmpeg seek/flush executed before cancellation was observed
        # at the scan boundary; the session stays usable afterwards.
        assert session.seek_count == 1
        resumed = _at(session, _time(Fraction(1, 25)))
    finally:
        session.close()

    assert resumed.presentation_time == Time.seconds(Fraction(1, 25))


def test_cancel_at_real_native_scan_boundary_keeps_exact_resume_pts() -> None:
    """A cancel during a forward native scan does not lose the cursor."""

    session = open_preview_video_session(_source("preview_25fps.mp4"))
    try:
        assert _at(session, Time.zero()).presentation_time == Time.zero()
        seeks = session.seek_count

        checks = 0

        def cancelled() -> bool:
            nonlocal checks
            checks += 1
            return checks >= 2

        with pytest.raises(PreviewVideoDecodeCancelled):
            _at(session, _time(Fraction(1, 25)), cancelled=cancelled)
        # Cancellation aborted the forward scan before another explicit seek,
        # and the bounded cursor/lookahead retention is preserved.
        assert session.seek_count == seeks
        assert session.retained_raw_frame_count <= 2
        resumed = _at(session, _time(Fraction(1, 25)))
    finally:
        session.close()

    assert resumed.presentation_time == Time.seconds(Fraction(1, 25))


def test_real_native_close_reclaims_retained_frames_and_is_idempotent() -> None:
    """Real native close releases the decoder and rejects later decodes."""

    session = open_preview_video_session(_source("preview_25fps.mp4"))
    assert _at(session, Time.zero()).presentation_time == Time.zero()
    assert _at(session, _time(Fraction(1, 50))).presentation_time == Time.zero()
    # Cursor at 0 plus the single bounded forward lookahead at 1/25.
    assert session.retained_raw_frame_count == 2

    session.close()
    session.close()

    assert session.closed is True
    assert session._native is None
    with pytest.raises(MediaError) as raised:
        _at(session, Time.zero())
    assert raised.value.code == "media_session_closed"


def test_cancel_token_interrupts_a_real_native_seek_and_recovers() -> None:
    """A pre-set cross-thread cancel flag maps to cancellation on the seek path.

    The flag is flipped before the call and no Python predicate is provided, so
    the abort is observed by the native session's own ``seek`` entry guard, not
    by FFmpeg's I/O interrupt callback.  Clearing the flag leaves the session
    usable at the exact PTS.
    """

    token = PreviewVideoCancelToken()
    session = open_preview_video_session(
        _source("preview_25fps.mp4"),
        cancel_token=token,
    )
    try:
        token.cancel()
        assert token.cancelled is True
        with pytest.raises(PreviewVideoDecodeCancelled):
            _at(session, Time.zero())

        token.reset()
        assert token.cancelled is False
        frame = _at(session, Time.zero())
    finally:
        session.close()

    assert frame.presentation_time == Time.zero()


def test_cancel_token_interrupts_a_real_native_forward_scan() -> None:
    """A pre-set cancel flag aborts a forward read at the native loop guard."""

    token = PreviewVideoCancelToken()
    session = open_preview_video_session(
        _source("preview_25fps.mp4"),
        cancel_token=token,
    )
    try:
        assert _at(session, Time.zero()).presentation_time == Time.zero()

        token.cancel()
        with pytest.raises(PreviewVideoDecodeCancelled):
            _at(session, _time(Fraction(1, 25)))

        token.reset()
        resumed = _at(session, _time(Fraction(1, 25)))
    finally:
        session.close()

    assert resumed.presentation_time == Time.seconds(Fraction(1, 25))


def test_open_preview_video_session_rejects_a_foreign_cancel_token() -> None:
    with pytest.raises(TypeError, match="cancel_token must be"):
        open_preview_video_session(
            _source("preview_25fps.mp4"),
            cancel_token=object(),  # type: ignore[arg-type]
        )
