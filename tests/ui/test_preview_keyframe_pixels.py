"""Real Preview native pixels follow the evaluated Opacity per frame.

Owner: ``movix.ui.qt``. The native Preview path decodes the physical fixture
and runs the shared compositor with the evaluated Clip Opacity of each frame.
This locks the Preview half of the animated-Opacity closure: intermediate
frames must darken as the animated opacity ramps down, not freeze the first
frame value.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native session are required for Preview pixels",
)

from movix.core import (  # noqa: E402
    ClipBlendMode,
    ClipTransform,
    ConformPolicy,
    ProgramCanvas,
    Time,
    TimeRange,
    VideoDisplayTransform,
)
from movix.program import (  # noqa: E402
    ProgramExecutionWindowVideo,
    ProgramExecutionWindowVideoSample,
    ProgramSourceKey,
)
import movix.ui.qt.real_media as real_media  # noqa: E402
from movix.core import StreamKind  # noqa: E402

from tests.ui.test_qt_real_media import (  # noqa: E402
    MEDIA_ROOT,
    _Recorder,
    _request,
    _submit,
    _target,
    _wait_for,
)


def _opacity_sample(
    base_request,
    *,
    opacity: Fraction,
    program_time: Time,
):
    """Build one window sample carrying an explicit evaluated opacity."""

    template = base_request.top_layer.window_sample
    assert isinstance(template, ProgramExecutionWindowVideoSample)
    video = template.video
    updated_video = ProgramExecutionWindowVideo(
        track_id=video.track_id,
        clip_id=video.clip_id,
        element_id=video.element_id,
        source=video.source,
        timeline_range=TimeRange(program_time, Time.seconds(10)),
        source_range=TimeRange(program_time, Time.seconds(10)),
        conform=video.conform,
        frame_rate=video.frame_rate,
        declared_duration=video.declared_duration,
        display_transform=video.display_transform,
        transform=video.transform,
        opacity=opacity,
        blend_mode=video.blend_mode,
        media_target=video.media_target,
        binding=video.binding,
        media_revision=video.media_revision,
        effects=video.effects,
        transition_group=video.transition_group,
        mix_weight=video.mix_weight,
        fade_color=video.fade_color,
    )
    return ProgramExecutionWindowVideoSample(
        video=updated_video,
        program_time=program_time,
        source_time=template.source_time,
        sample_time=template.sample_time,
        source_frame=template.source_frame,
    )


def _mean_luma(image) -> float:
    total = 0
    count = 0
    for y in range(0, image.height(), 7):
        for x in range(0, image.width(), 7):
            color = image.pixelColor(x, y)
            total += color.red() + color.green() + color.blue()
            count += 3
    return total / max(1, count)


def test_preview_pixels_ramp_with_evaluated_opacity(qt_application: object) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        luma: list[float] = []
        # A fixed decoded source frame isolates the evaluated Opacity: the only
        # input that changes between demands is the per-frame opacity value the
        # Program evaluator would produce for an animated track.
        sample_time = Time.seconds(Fraction(3, 25))
        for frame_index, opacity in enumerate(
            (Fraction(1), Fraction(3, 4), Fraction(1, 2), Fraction(1, 4), Fraction(0))
        ):
            request = _request(
                "preview_25fps.mp4",
                frame_index + 1,
                sample_time=sample_time,
            )
            sample = _opacity_sample(
                request, opacity=opacity, program_time=sample_time
            )
            before = len(recorder.frames)
            _submit(
                adapter,
                _replace_window_sample(request, sample, opacity=opacity),
            )
            assert _wait_for(
                qt_application, lambda: len(recorder.frames) == before + 1
            )
            luma.append(_mean_luma(recorder.frames[-1].image))
    finally:
        adapter.close()
    assert not recorder.errors
    for earlier, later in zip(luma, luma[1:]):
        assert earlier > later, luma
    assert luma[0] > luma[-1]
    assert luma[-1] <= max(2.0, luma[0] * 0.2)


def _replace_window_sample(request, sample, *, opacity: Fraction):
    from dataclasses import replace

    return replace(
        request,
        layers=(
            replace(
                request.top_layer,
                window_sample=sample,
                opacity=opacity,
            ),
        ),
    )
