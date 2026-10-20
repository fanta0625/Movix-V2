"""Real Preview native pixels obey the four Clip blend modes.

The native Preview path decodes two physical layers and passes them through the
one shared compositor. This test compares the delivered QImage bytes with the
same shared compositor fed by PyAV-decoded copies of the exact source frames, so
a Normal fallback or a second per-Preview blend implementation cannot pass.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import importlib.util

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native session are required for Preview pixels",
)

import av  # noqa: E402

from movix.core import (  # noqa: E402
    ClipBlendMode,
    ClipTransform,
    ProgramCanvas,
    Time,
    VideoDisplayTransform,
)
from movix.media import (  # noqa: E402
    CanvasCompositorLayer,
    compose_program_canvas_layers,
)
import movix.ui.qt.real_media as real_media  # noqa: E402

from tests.ui.test_qt_real_media import (  # noqa: E402
    MEDIA_ROOT,
    _Recorder,
    _request,
    _submit,
    _wait_for,
)

_NAME = "export_bt709_multistream.mp4"
_BOTTOM_FRAME = 1
_TOP_FRAME = 25


def _tight_rgb24(frame: object) -> bytes:
    # The oracle must use the same declared source-color policy as Preview and
    # Export (explicit BT.709 limited), not libavfilter's size heuristic.
    graph = av.filter.Graph()
    source = graph.add_buffer(template=frame)
    colorspace = graph.add(
        "colorspace", "iall=bt709:irange=tv:all=bt709:range=tv"
    )
    pixel_format = graph.add("format", "pix_fmts=rgb24")
    sink = graph.add("buffersink")
    graph.link_nodes(source, colorspace, pixel_format, sink)
    graph.configure()
    source.push(frame)
    rgb = sink.pull()
    width = rgb.width * 3
    plane = rgb.planes[0]
    output = bytearray()
    for row in range(rgb.height):
        start = row * plane.line_size
        output.extend(bytes(plane)[start : start + width])
    return bytes(output)


def _decode_frames(name: str, indexes: tuple[int, ...]) -> dict[int, bytes]:
    with av.open(str(MEDIA_ROOT / name)) as container:
        stream = container.streams.video[0]
        frames = list(container.decode(stream))
    return {index: _tight_rgb24(frames[index]) for index in indexes}


def _identity_request(request, prefix: str):
    layer = request.top_layer
    sample = layer.window_sample
    assert sample is not None
    video = sample.video
    track_id = f"track-{prefix}"
    clip_id = f"clip-{prefix}"
    element_id = f"element-{prefix}"
    updated_video = replace(
        video, track_id=track_id, clip_id=clip_id, element_id=element_id
    )
    updated_sample = replace(sample, video=updated_video)
    updated_layer = replace(
        layer,
        track_id=track_id,
        clip_id=clip_id,
        element_id=element_id,
        window_sample=updated_sample,
    )
    return replace(request, layers=(updated_layer,))


def _layered_request(request, mode: ClipBlendMode):
    bottom = _identity_request(
        _request(
            _NAME,
            1,
            sample_time=Time.seconds(Fraction(_BOTTOM_FRAME, 25)),
            stream_index=0,
            format_stream_id=1,
        ),
        "bottom",
    )
    top = _identity_request(
        _request(
            _NAME,
            1,
            sample_time=Time.seconds(Fraction(_TOP_FRAME, 25)),
            stream_index=0,
            format_stream_id=1,
        ),
        "top",
    )
    layer = top.top_layer
    sample = layer.window_sample
    assert sample is not None
    updated_video = replace(sample.video, blend_mode=mode)
    updated_layer = replace(
        layer,
        blend_mode=mode,
        window_sample=replace(sample, video=updated_video),
    )
    return replace(
        bottom,
        layers=(bottom.top_layer, updated_layer),
    )


def _expected_canvas(mode: ClipBlendMode, frames: dict[int, bytes]) -> bytes:
    layers = (
        CanvasCompositorLayer(
            frames[_BOTTOM_FRAME],
            160,
            96,
            VideoDisplayTransform(),
            Fraction(1, 1),
            ClipTransform(),
            Fraction(1),
            ClipBlendMode.NORMAL,
        ),
        CanvasCompositorLayer(
            frames[_TOP_FRAME],
            160,
            96,
            VideoDisplayTransform(),
            Fraction(1, 1),
            ClipTransform(),
            Fraction(1),
            mode,
        ),
    )
    return compose_program_canvas_layers(
        ProgramCanvas(160, 96, Fraction(1, 1)), layers
    )


def _difference(left: bytes, right: bytes) -> int:
    return max(abs(a - b) for a, b in zip(left, right))


def test_preview_pixels_follow_each_blend_mode(qt_application: object) -> None:
    frames = _decode_frames(_NAME, (_BOTTOM_FRAME, _TOP_FRAME))
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        outputs: dict[ClipBlendMode, bytes] = {}
        for generation, mode in enumerate(
            (
                ClipBlendMode.NORMAL,
                ClipBlendMode.MULTIPLY,
                ClipBlendMode.SCREEN,
                ClipBlendMode.OVERLAY,
            ),
            start=2,
        ):
            request = replace(
                _layered_request(_request(_NAME, generation), mode),
                generation=generation,
            )
            before = len(recorder.frames)
            _submit(adapter, request)
            assert _wait_for(
                qt_application, lambda: len(recorder.frames) == before + 1
            )
            image = recorder.frames[-1].image
            assert image.width() == 160 and image.height() == 96
            assert image.bytesPerLine() == image.width() * 3
            outputs[mode] = image.constBits().tobytes()
    finally:
        adapter.close()

    assert not recorder.errors
    normal = outputs[ClipBlendMode.NORMAL]
    # PyAV and the native decoder both normalize to RGB24; their decoder
    # differences are bounded, while a Normal fallback would move whole solid
    # regions by far more than this tolerance.
    for mode in (
        ClipBlendMode.NORMAL,
        ClipBlendMode.MULTIPLY,
        ClipBlendMode.SCREEN,
        ClipBlendMode.OVERLAY,
    ):
        expected = _expected_canvas(mode, frames)
        assert _difference(outputs[mode], expected) <= 6, mode
    assert _difference(outputs[ClipBlendMode.MULTIPLY], normal) > 8
    assert _difference(outputs[ClipBlendMode.SCREEN], normal) > 8
    assert _difference(outputs[ClipBlendMode.OVERLAY], normal) > 8
