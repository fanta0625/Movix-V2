"""Font reliability of the Program Preview caption burn-in.

Owner: ``movix.ui.qt``.  A missing caption font must never be silently replaced:
the shared native caption stage is asked for a restricted paint only when the
demand allows it, the substitution is reported with the frame, and the real
``ReferencePreviewPanel`` keeps a specific, non-blocking warning naming the
requested font, the temporary font and the affected Caption Track.

The restricted state is observation-only: it never mutates the Project, history,
dirty flag or revision.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import importlib.util
from pathlib import Path
from typing import Any

import pytest

from movix.core import (
    CaptionAlignment,
    CaptionBackground,
    CaptionColor,
    CaptionFont,
    CaptionLanguage,
    CaptionOutline,
    CaptionPosition,
    CaptionShadow,
    CaptionStyle,
    Time,
    TimeRange,
)
from movix.ui import PreviewCaptionRequest
from movix.ui.qt import WorkspaceWindow
from movix.ui.qt import real_media
from tests.ui.support.preview_caption_project import (
    CAPTION_TRACK_ID,
    GAP_BETWEEN_CUES,
    INSIDE_FIRST_CUE,
    MISSING_FONT_FAMILY,
    preview_caption_projects,
)
from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_real_media import (
    _Recorder,
    _request,
    _submit,
    _wait_for,
)


pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for Preview pixels",
)



def _caption_style(family: str) -> CaptionStyle:
    return CaptionStyle(
        font=CaptionFont(family),
        size_fraction=Fraction(1, 10),
        color=CaptionColor(255, 255, 255, 255),
        alignment=CaptionAlignment.CENTER,
        outline=CaptionOutline(enabled=True),
        shadow=CaptionShadow(),
        background=CaptionBackground(),
        position=CaptionPosition(Fraction(1, 2), Fraction(1, 2)),
        max_width_fraction=Fraction(9, 10),
    )


def _caption_request(
    *,
    family: str,
    fallback_allowed: bool,
    text: str = "CAPTION",
) -> PreviewCaptionRequest:
    return PreviewCaptionRequest(
        track_id="track-caption",
        cue_id="cue-unit",
        language=CaptionLanguage("en-US"),
        text=text,
        style=_caption_style(family),
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        frame_time=Time.zero(),
        fallback_allowed=fallback_allowed,
    )


def _decode(
    application: Any,
    caption: PreviewCaptionRequest | None,
) -> Any:
    """Decode the fixture frame through the real decoder adapter."""

    adapter = real_media.PyAVVideoDecoderAdapter()
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        request = _request(
            "preview_25fps.mp4",
            1,
            sample_time=Time.seconds(Fraction(3, 25)),
        )
        if caption is not None:
            request = replace(request, caption=caption)
        _submit(adapter, request)
        assert _wait_for(application, lambda: len(recorder.frames) == 1)
    finally:
        adapter.close()
    assert not recorder.errors
    return recorder.frames[0]


def _bytes_of(frame: Any) -> bytes:
    return frame.image.constBits().tobytes()


def test_missing_font_paints_a_restricted_frame_with_a_substituted_family(
    qt_application: Any,
) -> None:
    from movix.media import caption_font_families

    plain = _decode(qt_application, None)
    restricted = _decode(
        qt_application,
        _caption_request(family=MISSING_FONT_FAMILY, fallback_allowed=True),
    )
    record = restricted.caption
    assert record is not None
    assert record.restricted is True
    assert record.reason == real_media.CAPTION_REASON_FONT_UNAVAILABLE
    assert record.painted is True
    assert record.requested_family == MISSING_FONT_FAMILY
    assert record.painted_family != MISSING_FONT_FAMILY
    assert record.painted_family in caption_font_families()
    # The restricted paint still produced Program pixels from the shared stage.
    assert _bytes_of(restricted) != _bytes_of(plain)
    # The unpainted control frame carries no caption report at all.
    assert plain.caption is None


def test_refused_fallback_never_paints_and_stays_a_reliable_control(
    qt_application: Any,
) -> None:
    plain = _decode(qt_application, None)
    refused = _decode(
        qt_application,
        _caption_request(family=MISSING_FONT_FAMILY, fallback_allowed=False),
    )
    record = refused.caption
    assert record is not None
    assert record.restricted is True
    assert record.reason == real_media.CAPTION_REASON_FALLBACK_REFUSED
    assert record.painted is False
    # No substitute face may reach the Program pixels of a demand that forbids
    # the restricted route.
    assert _bytes_of(refused) == _bytes_of(plain)


def _latin_family_without_cjk(text: str) -> str:
    """Return an installed family that cannot draw ``text``."""

    from movix.media import caption_font_families, caption_missing_glyphs

    installed = {
        family.lower(): family for family in caption_font_families()
    }
    for candidate in ("Arial", "Segoe UI", "Calibri", "Tahoma"):
        family = installed.get(candidate.lower())
        if family is None:
            continue
        if caption_missing_glyphs(CaptionFont(family), (text,)):
            return family
    pytest.skip("no installed Latin caption font is missing the CJK cue glyphs")
    raise AssertionError("unreachable")


def test_missing_glyphs_are_reported_and_painted_with_a_fallback_face(
    qt_application: Any,
) -> None:
    text = "CJK 中文 CAPTION"
    family = _latin_family_without_cjk("中文")
    plain = _decode(qt_application, None)
    restricted = _decode(
        qt_application,
        _caption_request(family=family, fallback_allowed=True, text=text),
    )
    record = restricted.caption
    assert record is not None
    assert record.restricted is True
    assert record.reason == real_media.CAPTION_REASON_MISSING_GLYPHS
    assert record.painted is True
    assert record.requested_family == family
    assert ord("中") in record.missing_glyphs
    assert ord("文") in record.missing_glyphs
    # The fallback face still produced Program pixels; the record keeps this
    # frame explicitly unreliable.
    assert _bytes_of(restricted) != _bytes_of(plain)


def test_unavailable_font_family_surfaces_a_warning_without_touching_the_project(
    qt_application: object,
    tmp_path: Path,
) -> None:
    control_project, caption_project = preview_caption_projects(
        tmp_path,
        family=MISSING_FONT_FAMILY,
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        window.resize(1_920, 1_080)
        window.show()
        driver.process_events()
        assert window.open_project(caption_project) is not None
        driver.process_events()

        preview = driver.preview()
        preview.use_canonical_preview_raster()
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.displayed_frame_size() == (1_920, 1_080),
            description="initial accepted Program frame at the fixture canvas",
            timeout_ms=20_000,
        )
        runtime = window._current_runtime()
        assert runtime is not None
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        baseline = session.observe()

        inside = Time.seconds(INSIDE_FIRST_CUE)
        preview.seek_to_time(inside)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == inside,
            description="accepted Program frame inside the caption cue",
            timeout_ms=20_000,
        )
        frame = preview.root.qt_av_frame
        record = frame.caption
        assert record is not None
        assert record.restricted is True
        assert record.reason == real_media.CAPTION_REASON_FONT_UNAVAILABLE
        assert record.painted is True
        assert record.track_id == CAPTION_TRACK_ID
        assert record.requested_family == MISSING_FONT_FAMILY
        assert record.painted_family != MISSING_FONT_FAMILY

        warning = preview.root.caption_warning_text()
        assert warning, "a restricted caption frame must surface a warning"
        assert MISSING_FONT_FAMILY in warning
        assert record.painted_family in warning
        assert CAPTION_TRACK_ID in warning

        # The warning is persistent, not a one-shot message: it survives further
        # event-loop turns while the same restricted caption frame is displayed.
        for _ in range(3):
            driver.process_events()
        assert preview.root.caption_warning_text() == warning

        # Observation only: no Project, history, dirty or revision change.
        observed = session.observe()
        assert observed.state == baseline.state
        assert observed.editing.history == baseline.editing.history
        assert (
            observed.semantic_snapshot.sha256
            == baseline.semantic_snapshot.sha256
        )

        # A frame without a visible cue drops the restriction again, so the
        # warning always describes the pixels currently on screen.
        gap = Time.seconds(GAP_BETWEEN_CUES)
        preview.seek_to_time(gap)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == gap,
            description="accepted Program frame between the caption cues",
            timeout_ms=20_000,
        )
        assert preview.root.qt_av_frame.caption is None
        assert preview.root.caption_warning_text() == ""

        preview.seek_to_time(inside)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == inside
            and preview.root.caption_warning_text() != "",
            description="restricted caption warning restored on the cue frame",
            timeout_ms=20_000,
        )
        assert preview.root.caption_warning_text() == warning
        assert session.observe().state == baseline.state
    finally:
        window.close()
        driver.process_events()


def test_reliable_font_family_surfaces_no_warning(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.media import caption_font_families, caption_missing_glyphs

    installed = {
        family.lower(): family for family in caption_font_families()
    }
    family = installed.get("arial") or installed.get("segoe ui")
    if family is None or caption_missing_glyphs(
        CaptionFont(family), ("FIRST CAPTION",)
    ):
        pytest.skip("no installed Latin caption font is available")

    _control_project, caption_project = preview_caption_projects(
        tmp_path,
        family=family,
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        window.resize(1_920, 1_080)
        window.show()
        driver.process_events()
        assert window.open_project(caption_project) is not None
        driver.process_events()
        preview = driver.preview()
        preview.use_canonical_preview_raster()
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.displayed_frame_size() == (1_920, 1_080),
            description="initial accepted Program frame at the fixture canvas",
            timeout_ms=20_000,
        )
        inside = Time.seconds(INSIDE_FIRST_CUE)
        preview.seek_to_time(inside)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == inside,
            description="accepted Program frame inside the caption cue",
            timeout_ms=20_000,
        )
        record = preview.root.qt_av_frame.caption
        assert record is not None
        assert record.restricted is False
        assert record.reason == ""
        assert preview.root.caption_warning_text() == ""
    finally:
        window.close()
        driver.process_events()


def test_missing_glyph_cue_surfaces_a_warning_naming_the_code_points(
    qt_application: object,
    tmp_path: Path,
) -> None:
    family = _latin_family_without_cjk("中文")
    cue_text = "CJK 中文"
    _control_project, caption_project = preview_caption_projects(
        tmp_path,
        family=family,
        cues=(
            ("cue-first", cue_text, Fraction(1, 5), Fraction(1, 5)),
        ),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        window.resize(1_920, 1_080)
        window.show()
        driver.process_events()
        assert window.open_project(caption_project) is not None
        driver.process_events()
        preview = driver.preview()
        preview.use_canonical_preview_raster()
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.displayed_frame_size() == (1_920, 1_080),
            description="initial accepted Program frame at the fixture canvas",
            timeout_ms=20_000,
        )
        inside = Time.seconds(INSIDE_FIRST_CUE)
        preview.seek_to_time(inside)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == inside,
            description="accepted Program frame inside the caption cue",
            timeout_ms=20_000,
        )
        record = preview.root.qt_av_frame.caption
        assert record is not None
        assert record.restricted is True
        assert record.reason == real_media.CAPTION_REASON_MISSING_GLYPHS
        assert record.painted is True
        assert ord("中") in record.missing_glyphs
        warning = preview.root.caption_warning_text()
        assert family in warning
        assert str(ord("中")) in warning
        assert CAPTION_TRACK_ID in warning
    finally:
        window.close()
        driver.process_events()
