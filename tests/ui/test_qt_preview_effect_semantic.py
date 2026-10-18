"""Real Preview native execution applies the same Clip effect stack.

The adapter decodes the physical fixture and the shared native compositor runs
the effect stack before the Clip Transform, exactly as Export does. This locks
the Preview half of the shared-effect closure (the Export half is covered by
tests/export/test_effect_export_backend.py).
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    __import__("importlib").util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    ClipEffect,
    ClipEffectKind,
    CropEffectParams,
    Time,
    TimeRange,
)
from movix.program.execution_window import (  # noqa: E402
    ProgramExecutionWindowVideoSample,
)
import movix.ui.qt.real_media as real_media  # noqa: E402
from tests.ui.test_qt_real_media import (  # noqa: E402
    _Recorder,
    _replace_top_layer,
    _request,
    _submit,
    _wait_for,
)


def _crop_sample(request):
    layer = request.top_layer
    sample = layer.window_sample
    assert isinstance(sample, ProgramExecutionWindowVideoSample)
    video = sample.video
    effects = (
        ClipEffect(
            "effect-crop",
            ClipEffectKind.CROP,
            CropEffectParams(left=Fraction(1, 2)),
        ),
    )
    updated_video = type(video)(
        track_id=video.track_id,
        clip_id=video.clip_id,
        element_id=video.element_id,
        source=video.source,
        timeline_range=video.timeline_range,
        source_range=video.source_range,
        conform=video.conform,
        frame_rate=video.frame_rate,
        declared_duration=video.declared_duration,
        display_transform=video.display_transform,
        transform=video.transform,
        opacity=video.opacity,
        blend_mode=video.blend_mode,
        media_target=video.media_target,
        binding=video.binding,
        media_revision=video.media_revision,
        effects=effects,
        transition_group=video.transition_group,
        mix_weight=video.mix_weight,
        fade_color=video.fade_color,
    )
    updated_sample = ProgramExecutionWindowVideoSample(
        video=updated_video,
        program_time=sample.program_time,
        source_time=sample.source_time,
        sample_time=sample.sample_time,
        source_frame=sample.source_frame,
    )
    return _replace_top_layer(
        request,
        effects=effects,
        window_sample=updated_sample,
    )


def test_preview_native_frame_runs_the_crop_effect(qt_application: object) -> None:
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _request(
            "preview_25fps.mp4",
            1,
            sample_time=Time.seconds(Fraction(3, 25)),
        )
        _submit(adapter, _crop_sample(request))
        assert _wait_for(
            qt_application, lambda: len(recorder.frames) == 1
        )
    finally:
        adapter.close()
    assert not recorder.errors
    image = recorder.frames[0].image
    assert image.width() == 160
    assert image.height() == 96
    row = image.height() // 2
    left = image.pixelColor(image.width() // 4, row)
    right = image.pixelColor(image.width() * 3 // 4, row)
    # The cropped-away left half is transparent over the program black canvas.
    assert max(left.red(), left.green(), left.blue()) <= 16
    assert max(right.red(), right.green(), right.blue()) >= 40
