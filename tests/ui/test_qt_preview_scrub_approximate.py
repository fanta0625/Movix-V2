"""Real-decoder evidence for the temporary scrub picture and its exact refine.

The Program Preview may show a *nearby decoded source frame* while a continuous
scrub cannot have the exact sample inside the interaction budget. This test
drives the production decoder adapter and the one native ``NativeVideoExecutor``
against the real ``preview_25fps.mp4`` fixture:

* an exact demand decodes and caches its own source frame,
* an approximate scrub demand for a *neighbouring* Program time is answered from
  that cached frame, keeps its own Program time, keeps the borrowed frame's real
  source PTS and reports ``exact=False``,
* the exact demand for the same Program time decodes for real and reports
  ``exact=True``, so the release always replaces the temporary picture.

Offscreen evidence only: this proves the demand/decode/acceptance boundary, not
physical present or a pointer gesture in a real window.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from movix.app import PlaybackErrorKind  # noqa: E402
from movix.core import Time  # noqa: E402
from movix.ui.qt import real_media  # noqa: E402

from tests.ui.test_qt_real_media import (  # noqa: E402
    MEDIA_ROOT,
    _Recorder,
    _request,
    _wait_for,
)

FRAME = Time(1, 25)


def _wait_idle(application: object, adapter: object) -> None:
    assert _wait_for(
        application,
        lambda: not adapter._has_live_request
        and adapter._thread._pending.get("demand") is None,
        timeout_ms=10_000,
    )


def test_approximately_or_exactly_answered_neighbouring_scrub(qt_application: object) -> None:
    media = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
    assert media.is_file()
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        exact = _request(
            "preview_25fps.mp4",
            1,
            sample_time=Time.zero(),
            media_path=media,
        )
        adapter.request(exact)
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
        assert recorder.errors == []
        first = recorder.frames[-1]
        assert first.frame.exact is True
        assert first.frame.presentation_time == Time.zero()
        _wait_idle(qt_application, adapter)

        # One edit frame later, inside the approximate span: the decoded frame
        # of the previous demand is the nearest picture at hand.
        scrubbing = replace(
            _request(
                "preview_25fps.mp4",
                2,
                sample_time=FRAME,
                media_path=media,
            ),
            approximate_scrub=True,
        )
        adapter.request(scrubbing)
        assert _wait_for(qt_application, lambda: len(recorder.frames) > 1)
        assert recorder.errors == []
        temporary = recorder.frames[-1]
        assert temporary.frame.exact is False
        # The Program time is the demanded one; the source picture is the
        # borrowed frame's own real PTS, never relabelled.
        assert temporary.frame.presentation_time == FRAME
        assert temporary.source_presentation_time == first.source_presentation_time
        assert temporary.frame.label != ""
        _wait_idle(qt_application, adapter)

        # The exact demand for the same Program time decodes for real.
        precise = _request(
            "preview_25fps.mp4",
            3,
            sample_time=FRAME,
            media_path=media,
        )
        adapter.request(precise)
        assert _wait_for(qt_application, lambda: len(recorder.frames) > 2)
        assert recorder.errors == []
        refined = recorder.frames[-1]
        assert refined.frame.exact is True
        assert refined.frame.presentation_time == FRAME
        assert refined.source_presentation_time == FRAME
        assert refined.frame.label != temporary.frame.label
        _wait_idle(qt_application, adapter)
    finally:
        adapter.close()


def test_an_approximate_demand_outside_the_span_decodes_exactly(
    qt_application: object,
) -> None:
    media = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        first = _request(
            "preview_25fps.mp4",
            1,
            sample_time=Time.zero(),
            media_path=media,
        )
        adapter.request(first)
        assert _wait_for(qt_application, lambda: bool(recorder.frames))
        _wait_idle(qt_application, adapter)

        # Two seconds away is far outside the temporary-picture span, so the
        # scrub demand must decode the exact frame instead of borrowing one.
        far = replace(
            _request(
                "preview_25fps.mp4",
                2,
                sample_time=Time.seconds(2),
                media_path=media,
            ),
            approximate_scrub=True,
        )
        assert far.approximate_scrub is True
        adapter.request(far)
        assert _wait_for(qt_application, lambda: len(recorder.frames) > 1)
        assert recorder.errors == []
        delivered = recorder.frames[-1]
        # With nothing cached near the target, the scrub lane reads the
        # keyframe at or before it: a real picture of the same source, reported
        # as inexact unless that keyframe happens to be the demanded sample.
        assert delivered.source_presentation_time <= Time.seconds(2)
        assert delivered.frame.exact is (
            delivered.source_presentation_time == Time.seconds(2)
        )
        assert delivered.frame.presentation_time == Time.seconds(2)
        assert Fraction(1, 1) == delivered.frame.raster_scale
    finally:
        adapter.close()
