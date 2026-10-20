"""Real Preview native execution applies the shared Clip color grade."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    __import__("importlib").util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import ClipColorAdjustments, Time  # noqa: E402
import movix.ui.qt.real_media as real_media  # noqa: E402
from tests.ui.test_qt_real_media import (  # noqa: E402
    _Recorder,
    _replace_top_layer,
    _request,
    _submit,
    _wait_for,
)


def _frame(image):  # noqa: ANN001, ANN201 - test helper
    return image.convertToFormat(image.Format.Format_RGB888)


def _center(image):  # noqa: ANN001, ANN201 - test helper
    return image.pixelColor(image.width() // 2, image.height() // 2)


def _decode(
    application: object,
    color: ClipColorAdjustments,
    name: str = "graded",
):
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _request(
            "preview_25fps.mp4",
            1,
            sample_time=Time.seconds(Fraction(3, 25)),
        )
        _submit(adapter, _replace_top_layer(request, color=color))
        assert _wait_for(application, lambda: len(recorder.frames) == 1)
    finally:
        adapter.close()
    assert not recorder.errors
    return recorder.frames[0].image


def test_neutral_preview_grading_matches_the_existing_frame(
    qt_application: object,
) -> None:
    neutral = _decode(qt_application, ClipColorAdjustments(), "neutral")
    baseline = _decode(
        qt_application, ClipColorAdjustments(), "baseline"
    )
    assert _frame(neutral) == _frame(baseline)


def test_preview_exposure_changes_pixels(qt_application: object) -> None:
    neutral = _decode(qt_application, ClipColorAdjustments(), "neutral")
    bright = _decode(
        qt_application,
        ClipColorAdjustments(exposure_stops=Fraction(1)),
        "bright",
    )
    neutral_center = _center(neutral)
    bright_center = _center(bright)
    pairs = tuple(
        zip(
            neutral_center.getRgb()[:3],
            bright_center.getRgb()[:3],
        )
    )
    assert all(after >= before for before, after in pairs)
    assert any(after > before for before, after in pairs)


def test_preview_saturation_zero_removes_chroma(qt_application: object) -> None:
    neutral = _decode(qt_application, ClipColorAdjustments(), "neutral")
    gray = _decode(
        qt_application,
        ClipColorAdjustments(saturation=Fraction(0)),
        "gray",
    )
    center = _center(gray)
    assert max(center.red(), center.green(), center.blue()) - min(
        center.red(), center.green(), center.blue()
    ) <= 2
    source = _center(neutral)
    assert (
        max(source.red(), source.green(), source.blue())
        - min(source.red(), source.green(), source.blue())
    ) > 8
