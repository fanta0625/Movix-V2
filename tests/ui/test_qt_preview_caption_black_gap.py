"""Program Preview frames over a Program gap: the black canvas carries the cue.

A caption-only demand has no video layer.  The formal Preview path must still
produce a real Program frame: the shared compositor supplies the canonical black
canvas and the shared caption stage paints the cue, so a gap frame with a visible
main-Caption-Track cue shows caption pixels on black, a gap frame without one
stays a gap, and the fresh Program scopes measure the pixels that were painted.

The module opens one real Workspace session and records every observation, so
each test asserts on captured values instead of holding Qt objects across tests.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path
import time
from typing import Any

import pytest

from movix.app import FakePlaybackClock, PlaybackClockKind, PlaybackStatus
from movix.core import Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.preview_caption_project import (
    CAPTION_BAND_BOTTOM,
    CAPTION_BAND_TOP,
    CAPTION_TRACK_ID,
    preview_caption_projects,
)
from tests.ui.support.semantic import WorkspaceDriver

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for Preview pixels",
)

# The fixture Program has clip A on [0, 3/5), a real gap on [3/5, 1) and clip B
# on [1, 7/5).  This cue covers gap frames [17, 23), so frames 15, 16 and 23, 24
# are gap frames without a cue.
GAP_CUE = ("cue-gap", "GAP CAPTION", Fraction(17, 25), Fraction(6, 25))

FRAME_INSIDE_GAP_CUE = Fraction(19, 25)
FRAME_GAP_BEFORE_CUE = Fraction(16, 25)
FRAME_GAP_AFTER_CUE = Fraction(24, 25)
FRAME_VIDEO_AFTER_GAP = Fraction(30, 25)

_CANVAS = (1_920, 1_080)


def _canvas_raster_size(scale: Fraction) -> tuple[int, int]:
    return (
        round(_CANVAS[0] * scale),
        round(_CANVAS[1] * scale),
    )


def _open_gap_cue(qt_application: object, directory: Path) -> tuple[Any, ...]:
    """Open the caption fixture Project and return its real Preview runtime."""

    _, caption_project = preview_caption_projects(
        directory,
        family=_caption_font_family(),
        cues=(GAP_CUE,),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    window.resize(1_920, 1_080)
    window.show()
    driver.process_events()
    assert window.open_project(caption_project) is not None
    driver.process_events()
    preview = driver.preview()
    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    preview_runtime = runtime.preview_runtime
    # The per-tab Preview runtime binds its coordinator after admission, so a
    # caller may only observe the session owner once it exists.
    driver.wait_for(
        lambda: preview_runtime.coordinator is not None,
        description="Preview coordinator of the opened Project",
        timeout_ms=20_000,
    )
    return window, driver, preview, preview_runtime


def _deliver_preview_frame(preview_runtime: Any, frame: Any) -> None:
    """Deliver one frame through the production Preview delivery slot.

    ``QtAVPreviewController.accept_qt_video_frame`` is the public slot the real
    decoder adapter's ``qt_frame_ready`` signal is connected to, so this is the
    same boundary a late decode arrives on: the coordinator applies its own
    generation/tier acceptance and the panel applies its own display rule. No
    private owner (decoder thread, adapter or coordinator internals) is touched,
    and the delivery is synchronous, so no fixed wait is needed to observe it.
    """

    controller = preview_runtime.controller
    if controller is None:
        raise AssertionError("Preview runtime has no controller")
    controller.accept_qt_video_frame(frame)


def _gap_cue_frame(preview: Any) -> Any:
    """Return the accepted caption-only canvas frame of the gap cue, if any."""

    frame = preview.root.qt_av_frame
    if frame is None or frame.request.has_video_layers:
        return None
    if frame.request.timeline_time != Time.seconds(FRAME_INSIDE_GAP_CUE):
        return None
    return frame


def _caption_font_family() -> str:
    from movix.core import CaptionFont
    from movix.media import caption_font_families, caption_missing_glyphs

    text = GAP_CUE[1]
    for candidate in ("Segoe UI", "Arial", "Calibri", "Microsoft YaHei UI"):
        installed = {
            family.lower(): family for family in caption_font_families()
        }.get(candidate.lower())
        if installed is None:
            continue
        if not caption_missing_glyphs(CaptionFont(installed), (text,)):
            return installed
    pytest.skip("no installed caption font covers the fixture cue text")
    raise AssertionError("unreachable")


def _rows(frame: Any) -> list[bytes]:
    from PySide6.QtGui import QImage

    image = frame.image
    if image.format() != QImage.Format.Format_RGB888:
        image = image.convertToFormat(QImage.Format.Format_RGB888)
    assert image.bytesPerLine() == image.width() * 3
    data = image.constBits().tobytes()
    stride = image.bytesPerLine()
    return [
        data[row * stride : (row + 1) * stride] for row in range(image.height())
    ]


def _raw_canvas(frame: Any) -> bytes:
    """Return the accepted canvas bytes of one Program canvas frame."""

    from PySide6.QtGui import QImage

    image = frame.image
    if image.format() != QImage.Format.Format_RGB888:
        image = image.convertToFormat(QImage.Format.Format_RGB888)
    assert image.bytesPerLine() == image.width() * 3
    return image.constBits().tobytes()


def _band_and_outside(frame: Any) -> tuple[int, int]:
    """Count non-black bytes inside and outside the caption band."""

    inside = 0
    outside = 0
    for index, row in enumerate(_rows(frame)):
        painted = sum(1 for value in row if value)
        if CAPTION_BAND_TOP <= index < CAPTION_BAND_BOTTOM:
            inside += painted
        else:
            outside += painted
    return inside, outside


@pytest.fixture(scope="module")
def observed(qt_application: object, tmp_path_factory: Any) -> dict[str, Any]:
    directory = tmp_path_factory.mktemp("preview-black-gap")
    _, caption_project = preview_caption_projects(
        directory,
        family=_caption_font_family(),
        cues=(GAP_CUE,),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    captured: dict[str, Any] = {}
    try:
        window.resize(1_920, 1_080)
        window.show()
        driver.process_events()
        assert window.open_project(caption_project) is not None
        driver.process_events()
        preview = driver.preview()
        preview.use_canonical_preview_raster()
        preview.show_scopes(True)
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.displayed_frame_size() == (1_920, 1_080),
            description="initial accepted Program frame at the fixture canvas",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )

        # 1. The gap frame that carries the cue.
        inside_at = Time.seconds(FRAME_INSIDE_GAP_CUE)
        preview.seek_to_time(inside_at)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == inside_at,
            description="accepted Program frame inside the gap cue",
            timeout_ms=20_000,
        )
        gap_frame = preview.root.qt_av_frame
        captured["gap_frame"] = gap_frame
        captured["band_inside"], captured["band_outside"] = _band_and_outside(
            gap_frame
        )
        captured["scopes_inside"] = None
        driver.wait_for(
            lambda: preview.scopes_measurement() is not None,
            description="scopes measurement of the black gap caption frame",
            timeout_ms=20_000,
        )
        captured["scopes_inside"] = preview.scopes_measurement()

        # 2. A gap frame without a cue keeps the gap semantics.
        preview.seek_to_time(Time.seconds(FRAME_GAP_BEFORE_CUE))
        driver.wait_for(
            lambda: preview.root.qt_av_frame is None
            and (preview.transport_state() or {}).get("visual_status") == "gap",
            description="gap visual state before the cue",
            observe=lambda: (preview.transport_state() or {}).get(
                "visual_status"
            ),
            timeout_ms=20_000,
        )
        captured["gap_before_frame"] = preview.root.qt_av_frame

        # 3. Returning to the cue and leaving it again must not leave pixels.
        preview.seek_to_time(inside_at)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == inside_at,
            description="accepted Program frame inside the gap cue again",
            timeout_ms=20_000,
        )
        after_at = Time.seconds(FRAME_GAP_AFTER_CUE)
        preview.seek_to_time(after_at)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is None
            and (preview.transport_state() or {}).get("visual_status") == "gap",
            description="gap visual state after the cue",
            observe=lambda: (preview.transport_state() or {}).get(
                "visual_status"
            ),
            timeout_ms=20_000,
        )
        captured["gap_after_frame"] = preview.root.qt_av_frame
        # The stale caption-only frame of the previous state is refused.
        captured["stale_accepted"] = preview.root.set_av_preview_frame(
            gap_frame
        )
        driver.wait_for(
            lambda: preview.scopes_measurement() is None,
            description="scopes to drop the stale gap caption measurement",
            observe=preview.scopes_measurement,
            timeout_ms=20_000,
        )
        captured["scopes_after"] = preview.scopes_measurement()

        # 4. Real video after the gap is an ordinary decoded frame again.
        video_at = Time.seconds(FRAME_VIDEO_AFTER_GAP)
        preview.seek_to_time(video_at)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == video_at,
            description="accepted video Program frame after the gap",
            timeout_ms=20_000,
        )
        captured["video_frame"] = preview.root.qt_av_frame
        yield captured
    finally:
        # The per-test Qt boundary may already have disposed the window.
        try:
            window.close()
        except RuntimeError:
            pass
        driver.process_events()


def test_gap_frame_with_a_cue_is_a_black_canvas_with_caption_pixels(
    observed: dict[str, Any],
) -> None:
    frame = observed["gap_frame"]

    # The demand carries no video layer: the frame is the Program canvas.
    assert frame.request.has_video_layers is False
    assert frame.request.layers == ()
    assert frame.frame.clip_id == frame.request.timeline_id
    assert frame.media_path is None
    assert frame.caption is not None
    assert frame.caption.restricted is False
    assert frame.caption.track_id == CAPTION_TRACK_ID
    assert frame.caption.cue_id == GAP_CUE[0]

    inside = observed["band_inside"]
    outside = observed["band_outside"]
    assert inside > 500, f"caption glyph pixels expected, got {inside}"
    # The shared compositor produced the canonical black canvas, so nothing
    # outside the caption band may be non-black.
    assert outside == 0


def test_gap_frame_without_a_cue_stays_a_gap(
    observed: dict[str, Any],
) -> None:
    assert observed["gap_before_frame"] is None
    assert observed["gap_after_frame"] is None


def test_fresh_gap_caption_frame_feeds_the_program_scopes(
    observed: dict[str, Any],
) -> None:
    measurement = observed["scopes_inside"]
    assert measurement is not None
    assert measurement.width == 1_920
    assert measurement.height == 1_080
    histogram = measurement.luma_histogram
    # The black canvas dominates the histogram and the painted caption adds
    # bright pixels that a cue-free gap frame cannot have.
    assert histogram[0] > 0
    assert sum(histogram[200:]) > 0
    # Leaving the cue invalidates that measurement instead of reusing it.
    assert observed["scopes_after"] is None


def test_stale_gap_caption_frame_is_rejected_by_the_panel(
    observed: dict[str, Any],
) -> None:
    # The panel refuses pixels that belong to a previous state, so a late
    # caption frame can never paint over the current Program frame.
    assert observed["stale_accepted"] is False


def test_video_frame_after_the_gap_is_not_a_program_canvas_frame(
    observed: dict[str, Any],
) -> None:
    frame = observed["video_frame"]
    assert frame.request.has_video_layers is True
    assert frame.caption is None
    assert frame.media_path is not None

class _ExactSessionClock:
    """Adopt the existing clock port so playback presents every edit frame.

    The Play intent, the controller's own pump and the shared canvas/caption
    stages stay exactly what the product runs. Only the session clock is
    advanced explicitly, because the wall-clock-paced pump of a loaded machine
    can step over this cue's 240 ms window between two wakeups: the transport
    then skips those Program frames by design (late frames are never shown at a
    wrong time), so a wall-clock observation is a race instead of a property.
    """

    def __init__(self, coordinator: Any) -> None:
        self._coordinator = coordinator
        self._original = coordinator._clock
        self.clock = FakePlaybackClock(coordinator._clock.now)
        coordinator._clock = self.clock

    def advance(self, step: Time) -> None:
        self.clock.advance(step)

    def close(self) -> None:
        self._coordinator._clock = self._original


def _present_one_step(
    driver: WorkspaceDriver,
    exact: "_ExactSessionClock",
    coordinator: Any,
    *,
    step: Time = Time(1, 100),
    timeout_ms: int = 10_000,
) -> None:
    """Advance the exact clock one step and wait for the real pump to show it."""

    before = coordinator.state.position
    exact.advance(step)
    deadline = time.monotonic() + timeout_ms / 1_000
    while coordinator.state.position <= before:
        driver.process_events()
        state = coordinator.state
        if state.playback_status in (
            PlaybackStatus.ENDED,
            PlaybackStatus.ERROR,
        ):
            raise AssertionError(
                "playback stopped while presenting Program "
                f"{before}: {state.playback_status}"
            )
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"the Preview pump never presented Program {before} "
                f"within {timeout_ms} ms"
            )
        time.sleep(0.001)


def test_playback_through_the_gap_paints_the_cue(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Playback over a Program gap delivers the caption frame like a seek.

    The transport is really playing through the gap: the Play button starts it,
    the controller's own pump advances it, and every displayed frame is the
    accepted Program canvas frame of the current demand. The exact session clock
    makes the crossing deterministic, so the cue is presented frame by frame
    instead of depending on where a wall-clock pump happens to land.
    """

    window, driver, preview, preview_runtime = _open_gap_cue(
        qt_application, tmp_path / "playback"
    )
    coordinator = preview_runtime.coordinator
    exact = _ExactSessionClock(coordinator)
    cue_start = Time.seconds(GAP_CUE[2])
    cue_end = Time.seconds(GAP_CUE[2] + GAP_CUE[3])
    cue_frames = [
        Time.seconds(Fraction(index, 25)) for index in range(17, 23)
    ]
    try:
        preview.use_canonical_preview_raster()
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.displayed_frame_size() == _CANVAS,
            description="initial accepted Program frame at the fixture canvas",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )
        # Start one edit frame before the cue so playback crosses into the gap.
        preview.seek_to_time(Time.seconds(Fraction(16, 25)))
        driver.process_events()
        assert coordinator.state.video_request is None
        preview.click_play()
        driver.wait_for(
            lambda: coordinator.state.playback_status
            is PlaybackStatus.PLAYING,
            description="playing transport on the Program gap",
            timeout_ms=10_000,
        )
        # The fixture's remaining Program has no linked audio content, so the
        # accepted master is this session's monotonic clock.
        assert coordinator.state.clock_kind is PlaybackClockKind.MONOTONIC

        def _current_caption_frame() -> Any:
            frame = preview.root.qt_av_frame
            state = coordinator.state
            if frame is None or state.video_request is None:
                return None
            if frame.request != state.video_request:
                return None
            if frame.request.has_video_layers or frame.caption is None:
                return None
            if not cue_start <= state.position < cue_end:
                return None
            return frame

        presented: dict[Fraction, Any] = {}

        def _observe_current_caption_frame() -> None:
            frame = _current_caption_frame()
            if frame is not None:
                presented[frame.request.timeline_time.to_fraction()] = frame

        for _ in range(120):
            _observe_current_caption_frame()
            if len(presented) == len(cue_frames):
                break
            assert coordinator.state.playback_status is PlaybackStatus.PLAYING
            _present_one_step(driver, exact, coordinator)
        _observe_current_caption_frame()

        # Every cue frame was shown as the accepted canvas frame of its own
        # Program time, and nothing outside the cue window was claimed as one.
        assert sorted(presented) == [at.to_fraction() for at in cue_frames]

        # Leaving the cue returns the monitor to the cue-free gap: no stale
        # caption frame stays on screen.
        for _ in range(30):
            if coordinator.state.position >= cue_end:
                break
            _present_one_step(driver, exact, coordinator)
        assert coordinator.state.position >= cue_end
        assert coordinator.state.playback_status is PlaybackStatus.PLAYING
        driver.wait_for(
            lambda: coordinator.state.video_request is None,
            description="cue-free gap demand after the cue",
            observe=lambda: coordinator.state.visual_status,
            timeout_ms=20_000,
        )
        assert preview.root.qt_av_frame is None

        preview.click_pause()
        driver.process_events()
        assert coordinator.state.requested_playing is False

        first = presented[cue_frames[0].to_fraction()]
        assert first.caption.cue_id == GAP_CUE[0]
        assert first.caption.restricted is False
        assert first.frame.presentation_time == cue_frames[0]
        assert coordinator.preview_raster_scale == Fraction(1)
        inside, outside = _band_and_outside(first)
        assert inside > 500
        assert outside == 0
        for frame in presented.values():
            assert frame.caption.cue_id == GAP_CUE[0]
            assert frame.frame.presentation_time == frame.request.timeline_time
            assert frame.request.raster_scale == Fraction(1)
            assert (frame.image.width(), frame.image.height()) == _CANVAS

        # Playback is not a second rendering path: the very same Program time
        # produces the identical canvas pixels on demand.
        def _canvas_frame_at(at: Time) -> Any:
            frame = preview.root.qt_av_frame
            if frame is None or frame.request.has_video_layers:
                return None
            return frame if frame.request.timeline_time == at else None

        preview.seek_to_time(cue_frames[0])
        driver.wait_for(
            lambda: _canvas_frame_at(cue_frames[0]) is not None,
            description="paused canvas frame of the cue's first time",
            observe=lambda: preview.displayed_frame_size(),
            timeout_ms=20_000,
        )
        replayed = _canvas_frame_at(cue_frames[0])
        assert replayed.caption is not None
        assert _raw_canvas(replayed) == _raw_canvas(first)
    finally:
        exact.close()
        try:
            window.close()
        except RuntimeError:
            pass
        driver.process_events()


def test_a_caption_only_gap_frame_is_rederived_for_another_tier(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A layer-less Program frame follows the tier instead of freezing.

    A demand without video layers decodes nothing, so its derived canvas frame
    is composed by the Qt bridge. Switching the tier keeps the accepted picture
    on screen (no black flash) but must compose the new tier's frame: the
    request is the only owner of the tier, and the old pixels are one Program
    time of *another* raster.
    """

    window, driver, preview, preview_runtime = _open_gap_cue(
        qt_application, tmp_path
    )
    coordinator = preview_runtime.coordinator
    try:
        preview.select_preview_quality("quarter")
        preview.seek_to_time(Time.seconds(FRAME_INSIDE_GAP_CUE))
        driver.wait_for(
            lambda: _gap_cue_frame(preview) is not None
            and preview.displayed_frame_size() == (480, 270),
            description="caption-only gap frame at the quarter tier",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )
        quarter = _gap_cue_frame(preview)
        assert quarter.request.raster_scale == Fraction(1, 4)
        assert quarter.caption is not None
        assert quarter.caption.restricted is False

        # The monitor must never lose its picture while the new tier is derived.
        preview.select_preview_quality("full")
        for _ in range(400):
            driver.process_events()
            assert preview.has_preview_image(), (
                "the monitor lost its canvas-only picture during a tier change"
            )
            if preview.displayed_frame_size() == _CANVAS:
                break
        assert preview.displayed_frame_size() == _CANVAS

        clear = _gap_cue_frame(preview)
        assert clear.request.raster_scale == Fraction(1)
        assert clear.request.timeline_time == quarter.request.timeline_time
        assert clear.frame.raster_scale == Fraction(1)
        assert (clear.image.width(), clear.image.height()) == _CANVAS
        assert clear.caption is not None
        assert clear.caption.cue_id == GAP_CUE[0]

        # A late low-tier canvas frame of the same Program time may never
        # replace the accepted clear picture.
        _deliver_preview_frame(preview_runtime, quarter)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is clear
            and coordinator.state.frame == clear.frame,
            description="clear canvas frame after a late low-tier delivery",
            observe=preview.displayed_frame_size,
            timeout_ms=5_000,
        )
        driver.process_events()
        assert preview.displayed_frame_size() == _CANVAS
        assert preview.root.qt_av_frame is clear
        assert coordinator.state.frame == clear.frame
        assert coordinator.state.video_request.raster_scale == Fraction(1)
    finally:
        try:
            window.close()
        except RuntimeError:
            pass
        driver.process_events()


def test_a_caption_only_gap_frame_follows_the_automatic_ceiling(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The automatic restore also re-derives a layer-less Program frame.

    The monitor geometry owns the automatic ceiling and reports itself from the
    real window size. A caption-only gap frame must follow that ceiling down and
    back up like a decoded frame would, without ever editing the Project.
    """

    window, driver, preview, preview_runtime = _open_gap_cue(
        qt_application, tmp_path
    )
    coordinator = preview_runtime.coordinator
    runtime = window._current_runtime()
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )

    def _ceiling_frame_settled() -> bool:
        frame = _gap_cue_frame(preview)
        return (
            frame is not None
            and frame.request.raster_scale == coordinator.preview_raster_scale
            and preview.displayed_frame_size()
            == _canvas_raster_size(coordinator.preview_raster_scale)
        )

    try:
        preview.seek_to_time(Time.seconds(FRAME_INSIDE_GAP_CUE))
        driver.wait_for(
            lambda: _gap_cue_frame(preview) is not None
            and _gap_cue_frame(preview).request.raster_scale
            == coordinator.preview_raster_scale,
            description="caption-only gap frame at the automatic ceiling",
            timeout_ms=20_000,
        )
        before = session.observe()
        ceiling = coordinator.preview_raster_scale
        if ceiling == Fraction(1, 4):
            pytest.skip("the fixture monitor is already at the coarsest tier")
        assert preview.displayed_frame_size() == _canvas_raster_size(ceiling)

        # A smaller Monitor window draws fewer physical pixels, so the automatic
        # ceiling drops and the canvas-only frame must be re-derived for it.
        window.resize(1_280, 720)
        driver.wait_for(
            lambda: coordinator.preview_raster_scale < ceiling,
            description="automatic ceiling of the smaller monitor",
            observe=lambda: coordinator.preview_raster_scale,
            timeout_ms=15_000,
        )
        coarse = coordinator.preview_raster_scale
        driver.wait_for(
            _ceiling_frame_settled,
            description="caption-only gap frame at the coarser ceiling",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )
        assert _gap_cue_frame(preview).caption is not None

        # Restoring the Monitor window restores the ceiling and the clear frame.
        window.resize(1_920, 1_080)
        driver.wait_for(
            lambda: coordinator.preview_raster_scale == ceiling,
            description="automatic ceiling after restoring the monitor size",
            observe=lambda: coordinator.preview_raster_scale,
            timeout_ms=15_000,
        )
        driver.wait_for(
            _ceiling_frame_settled,
            description="caption-only gap frame at the restored ceiling",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )
        assert preview.displayed_frame_size() == _canvas_raster_size(ceiling)

        after = session.observe()
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert not after.editing.history.can_undo
        assert not after.editing.history.can_redo
    finally:
        try:
            window.close()
        except RuntimeError:
            pass
        driver.process_events()
