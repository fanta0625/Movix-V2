"""Real Workspace coverage of the session-only preview raster quality.

The formal Workspace, its Program Monitor and the real Preview runtime are
driven through the existing semantic Driver.  Only the existing production port
boundaries are injected: the playback clock fixes the transport so the adaptive
policy is deterministic, and the video-decoder request is deferred by the
existing adapter method so a real over-budget request can be produced without
touching Program state.

Covered here: the default automatic choice, every manual tier, the automatic
downgrade and the settled restore, a late low-tier frame never replacing the
clear picture, a non-accumulating close, the paused seek schedule, the real
monitor zoom feedback and the fact that a tier change never edits the Project,
the history or the dirty flag.
"""

from __future__ import annotations

from fractions import Fraction
import os
from pathlib import Path
import shutil
import time

import pytest
from PySide6.QtWidgets import QApplication

from movix.app import (
    FakePlaybackClock,
    PreviewDisplayCost,
    PreviewQualityChoice,
)
from movix.app.workspace import WorkspaceOperationError
from movix.core import (
    Clip,
    ClipCompositing,
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoColorInterpretation,
)
from movix.media import (
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    probe_local_media,
)
from movix.ui.qt import WorkspaceWindow

from tests.ui.support.composite import video_element
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"

_OVER_BUDGET = Time(1, 10)
"""One formal request that costs 2.5 edit frames at the fixture's 25 fps."""

_CANVAS = (1_920, 1_080)
"""Program canvas of the Preview fixture Project."""

_EDIT_RATE = FrameRate(25, 1)
"""Sequence edit rate of the Preview fixture Project."""


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _prepare_preview_project(tmp_path: Path) -> Path:
    for name in ("preview_25fps.mp4", "preview_project.movix.json"):
        shutil.copy2((_FIXTURES / name).resolve(), tmp_path / name)
    return tmp_path / "preview_project.movix.json"


def _admitted_preview_project(tmp_path: Path) -> Path:
    """Write one admitted Preview Project that owns its media baseline.

    The Program Monitor zoom control lives in the Clip compositing editor, which
    only binds a video Clip whose admission baseline is part of the Project.
    The shared Preview fixture predates that field, so this fixture records the
    same baseline the admission path writes from the real probe of the same
    media file.
    """

    media = tmp_path / "preview_25fps.mp4"
    shutil.copy2((_FIXTURES / "preview_25fps.mp4").resolve(), media)
    stat = media.stat()
    probe = probe_local_media(
        media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Preview quality monitor project",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE,
            ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-preview-quality",
        name="Preview quality media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS
            if os.name == "nt"
            else MediaPathFlavor.POSIX,
            str(media.resolve()).replace(os.sep, "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=f"{stat.st_dev}:{stat.st_ino}",
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={0: "video-preview-quality"},
        confirmed_stream_ids=("video-preview-quality",),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id=asset.id,
            stream_id="video-preview-quality",
            primaries=ColorPrimaries.BT709,
            transfer=ColorTransfer.BT709,
            matrix=ColorMatrix.BT709,
            range=ColorRange.LIMITED,
            origin=ColorInterpretationOrigin.CONFIRMED,
            confirmed_fields=(
                ColorMetadataField.PRIMARIES,
                ColorMetadataField.TRANSFER,
                ColorMetadataField.MATRIX,
                ColorMetadataField.RANGE,
            ),
            source_size_bytes=stat.st_size,
            source_modified_time_ns=stat.st_mtime_ns,
        )
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("v1")
    editor.insert_clip(
        "v1",
        Clip(
            id="clip-quality",
            name="clip-quality",
            timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
            elements=(
                video_element(
                    "clip-quality-video",
                    asset.id,
                    "video-preview-quality",
                    duration=Time.seconds(2),
                ),
            ),
            primary_element_id="clip-quality-video",
            compositing=ClipCompositing(),
        ),
    )
    target = tmp_path / "preview_quality_monitor.movix.json"
    project.save_json(target)
    return target


def _open_preview(
    qapp: QApplication,
    tmp_path: Path,
    *,
    project_file: Path | None = None,
):
    if project_file is None:
        project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()
    window.open_project(project_file)
    driver.process_events()
    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled and preview.has_preview_image(),
        description="initial accepted Program frame",
        timeout_ms=15_000,
    )
    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    preview_runtime = runtime.preview_runtime
    coordinator = preview_runtime.coordinator
    assert coordinator is not None
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    return window, driver, preview, runtime, preview_runtime, session


def _freeze_clock(coordinator) -> tuple[FakePlaybackClock, object]:
    """Adopt the existing clock port as the deterministic session clock."""

    clock = FakePlaybackClock(coordinator._clock.now)
    original = coordinator._clock
    coordinator._clock = clock
    return clock, original


class _HeldVideoRequests:
    """Hold the authoritative decode at the existing video-decoder port.

    The Program Preview keeps issuing its own demand through the unchanged
    runtime; the test only decides *when* that authoritative decode starts, so
    a real request can cost real (frozen-clock) time without a slow machine, a
    fake decoder or any Program change.
    """

    def __init__(self, adapter: object) -> None:
        self._adapter = adapter
        self._original = adapter.request
        self.pending: list[object] = []
        adapter.request = self._hold

    def _hold(self, request: object) -> None:
        self.pending.append(request)

    def release(self) -> None:
        """Start only the newest held demand; older demands are superseded."""

        if not self.pending:
            return
        request = self.pending[-1]
        self.pending.clear()
        self._original(request)

    def close(self) -> None:
        self.pending.clear()
        try:
            del self._adapter.request
        except AttributeError:  # pragma: no cover - defensive
            pass


def _run_until(
    driver: WorkspaceDriver,
    held: _HeldVideoRequests,
    predicate,
    *,
    description: str,
    timeout_ms: int = 30_000,
) -> None:
    """Pump the real event loop while the held decode is allowed to start."""

    deadline = time.monotonic() + timeout_ms / 1_000
    while True:
        held.release()
        driver.process_events()
        if predicate():
            return
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out waiting for {description}")
        time.sleep(0.001)


def _raster_size(scale: Fraction) -> tuple[int, int]:
    return (
        round(_CANVAS[0] * scale),
        round(_CANVAS[1] * scale),
    )


def _expected_ceiling(pixels: tuple[int, int]) -> Fraction:
    """Restate the documented ceiling rule for the fixture canvas.

    The automatic ceiling is the smallest tier whose raster still covers the
    physical pixels the monitor draws (``Effects §7.5``); the one-pixel slack
    absorbs widget size × DPR rounding, exactly like the owner does.
    """

    width, height = pixels
    for scale in (Fraction(1, 4), Fraction(1, 2), Fraction(1)):
        if (
            _CANVAS[0] * scale >= width - 1
            and _CANVAS[1] * scale >= height - 1
        ):
            return scale
    return Fraction(1)


def test_default_quality_is_automatic_and_the_demand_is_the_canvas_raster(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    window, driver, preview, _runtime, preview_runtime, session = _open_preview(
        qapp, tmp_path
    )
    try:
        coordinator = preview_runtime.coordinator
        assert preview.preview_quality_choices() == (
            "auto",
            "full",
            "half",
            "quarter",
        )
        assert preview.preview_quality() == "auto"
        assert coordinator.state.preview_quality is PreviewQualityChoice.AUTO
        request = coordinator.state.video_request
        assert request is not None
        # The Program canvas itself is never replaced by a preview raster: only
        # the derived tier changes, and the automatic ceiling follows the
        # physical pixels this monitor really draws.
        canvas = request.canvas
        assert (canvas.width_pixels, canvas.height_pixels) == (1_920, 1_080)
        scale = request.raster_scale
        assert scale in (Fraction(1), Fraction(1, 2), Fraction(1, 4))
        assert request.raster_scale == coordinator.preview_raster_scale
        size = preview.displayed_frame_size()
        assert size is not None
        assert size == (
            round(1_920 * scale),
            round(1_080 * scale),
        )
        observed = session.observe()
        assert not observed.state.is_dirty
    finally:
        window.close()
        driver.process_events()


@pytest.mark.parametrize(
    ("value", "expected"),
    (
        ("full", (1_920, 1_080)),
        ("half", (960, 540)),
        ("quarter", (480, 270)),
    ),
)
def test_manual_tier_changes_the_delivered_preview_raster_only(
    qapp: QApplication,
    tmp_path: Path,
    value: str,
    expected: tuple[int, int],
) -> None:
    window, driver, preview, _runtime, preview_runtime, session = _open_preview(
        qapp, tmp_path
    )
    try:
        coordinator = preview_runtime.coordinator
        before = session.observe()
        revision_before = before.state.project_revision

        preview.select_preview_quality(value)
        driver.wait_for(
            lambda: preview.displayed_frame_size() == expected,
            description=f"{value} preview raster to be accepted",
            timeout_ms=15_000,
        )
        assert preview.preview_quality() == value
        assert coordinator.state.preview_raster_scale == {
            "full": Fraction(1),
            "half": Fraction(1, 2),
            "quarter": Fraction(1, 4),
        }[value]
        # The visible feedback states the ratio, not a pixel count.
        assert preview.preview_quality_status_text() in ("Full", "1/2", "1/4")
        # Project/history/dirty/revision are untouched by a monitor tier.
        after = session.observe()
        assert after.state.project_revision == revision_before
        assert after.state.is_dirty is False
        assert not after.editing.history.can_undo
        assert not after.editing.history.can_redo
        # The Program canvas keeps its full size in the Project.
        canvas = coordinator.state.video_request.canvas
        assert (canvas.width_pixels, canvas.height_pixels) == (1_920, 1_080)
    finally:
        window.close()
        driver.process_events()


def test_a_tier_change_never_blanks_the_monitor(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """The accepted picture stays on screen while the new tier is produced."""

    window, driver, preview, _runtime, preview_runtime, session = _open_preview(
        qapp, tmp_path
    )
    try:
        coordinator = preview_runtime.coordinator
        before = session.observe()
        preview.select_preview_quality("quarter")
        # Poll the real panel through the whole transition: the picture may be
        # the previous tier's raster, but it must never disappear.
        for _ in range(400):
            driver.process_events()
            assert preview.has_preview_image(), (
                "the monitor lost its accepted picture during a tier change"
            )
            if preview.displayed_frame_size() == (480, 270):
                break
        assert preview.displayed_frame_size() == (480, 270)
        after = session.observe()
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert coordinator.state.preview_raster_scale == Fraction(1, 4)
    finally:
        window.close()
        driver.process_events()


def test_automatic_mode_follows_the_monitor_pixels_and_restores_clarity(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """The real monitor reports its physical pixels to the automatic ceiling.

    The load-adaptive downgrade inside one tier is covered deterministically at
    the coordinator boundary (``tests/app/test_av_preview_quality.py``), because
    a real decoder on this machine must not be made artificially slow. Here the
    real Workspace proves the parts only the product path can show: the monitor
    feedback, the actual delivered raster of every automatic tier and the
    zero-Project-side-effect restore.
    """

    window, driver, preview, _runtime, preview_runtime, session = _open_preview(
        qapp, tmp_path
    )
    try:
        coordinator = preview_runtime.coordinator
        assert preview.preview_quality() == "auto"

        # A quarter-size monitor: the automatic ceiling is the nearest tier that
        # still covers the physical pixels the canvas is drawn at.
        coordinator.set_monitor_display_pixels(480, 270)
        driver.wait_for(
            lambda: preview.displayed_frame_size() == (480, 270),
            description="automatic quarter raster for a small monitor",
            timeout_ms=15_000,
        )
        assert preview.preview_quality_status_text().endswith("1/4")

        # A larger monitor restores the clearer tier. The Program Monitor is
        # idle here, so the settled ceiling is published immediately.
        before = session.observe()
        coordinator.set_monitor_display_pixels(960, 540)
        driver.wait_for(
            lambda: preview.displayed_frame_size() == (960, 540),
            description="automatic half raster for a larger monitor",
            timeout_ms=15_000,
        )
        assert coordinator.preview_raster_scale == Fraction(1, 2)
        assert coordinator.quality_settle_pending is False
        assert preview.preview_quality_status_text().endswith("1/2")

        after = session.observe()
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert not after.editing.history.can_undo
        assert not after.editing.history.can_redo
        canvas = coordinator.state.video_request.canvas
        assert (canvas.width_pixels, canvas.height_pixels) == (1_920, 1_080)
    finally:
        window.close()
        driver.process_events()


def test_repeated_tier_changes_and_close_leave_no_resources_behind(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    window, driver, preview, runtime, preview_runtime, session = _open_preview(
        qapp, tmp_path
    )
    coordinator = preview_runtime.coordinator
    try:
        for value in ("half", "quarter", "full", "half", "full", "auto"):
            preview.select_preview_quality(value)
            driver.wait_for(
                lambda: coordinator.state.preview_quality
                is {
                    "auto": PreviewQualityChoice.AUTO,
                    "full": PreviewQualityChoice.FULL,
                    "half": PreviewQualityChoice.HALF,
                    "quarter": PreviewQualityChoice.QUARTER,
                }[value],
                description=f"quality choice {value} applied",
                timeout_ms=15_000,
            )
        # Every request identity, lease and frame buffer stays explicitly bounded.
        assert coordinator.state.preview_quality is PreviewQualityChoice.AUTO
        observed = session.observe()
        assert observed.state.is_dirty is False
        frames = len(coordinator._video_frames)
        assert frames <= coordinator._MAX_BUFFERED_VIDEO_FRAMES
        window.close()
        driver.process_events()
        assert preview_runtime.is_closed
        # The closed tab owns no session any more; asking for it is a structured
        # rejection rather than a leaked owner.
        with pytest.raises(WorkspaceOperationError):
            window.workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
    finally:
        if not window.isHidden():
            window.close()
            driver.process_events()


def _is_larger(
    pixels: tuple[int, int] | None,
    reference: tuple[int, int],
) -> bool:
    return (
        pixels is not None
        and pixels[0] > reference[0]
        and pixels[1] > reference[1]
    )


def test_paused_seeking_keeps_the_automatic_policy_scheduled_and_settles(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """A paused, automatic Preview must still run the adaptive policy.

    The automatic tier starts at the monitor ceiling, so "restore clarity" is
    not pending and the only reason to keep the existing pump alive is the user
    interaction itself. Real Program seeks are driven through the Preview
    playhead; freezing the existing clock port is what makes one formal request
    genuinely over budget. Nothing here calls the scheduler by hand: the QTimer
    of the Qt controller is the only wakeup, and it is stopped again once the
    interaction settles.
    """

    window, driver, preview, _runtime, preview_runtime, session = _open_preview(
        qapp, tmp_path
    )
    coordinator = preview_runtime.coordinator
    controller = preview_runtime.controller
    tuning = coordinator.quality_tuning
    clock, original_clock = _freeze_clock(coordinator)
    held = _HeldVideoRequests(preview_runtime._video_decoder)
    try:
        ceiling = coordinator.preview_raster_scale
        assert ceiling > Fraction(1, 4), (
            "the fixture monitor needs at least one coarser automatic tier"
        )
        assert coordinator.quality_settle_pending is False
        assert controller.timer_active is False

        # Real paused seeks inside clip A (frames 2..14 of the fixture Program).
        downgraded_after = None
        for index in range(2, 15):
            preview.seek_to_time(Time.frames(index, _EDIT_RATE))
            sample_time = coordinator.state.video_time
            # Paused seeking is an interaction: the same pump must be running
            # before any evidence can move the tier.
            assert controller.timer_active is True
            clock.advance(_OVER_BUDGET)
            _run_until(
                driver,
                held,
                lambda: (
                    coordinator.state.frame is not None
                    and coordinator.state.frame.presentation_time
                    == sample_time
                ),
                description=f"accepted paused seek frame {index}",
            )
            if coordinator.preview_raster_scale < ceiling:
                downgraded_after = index - 1
                break

        assert downgraded_after is not None, (
            "sustained over-budget paused seeking never lowered the tier"
        )
        assert downgraded_after >= tuning.over_budget_samples
        assert coordinator.preview_raster_scale < ceiling
        assert coordinator.state.video_request is not None
        assert (
            coordinator.state.video_request.raster_scale
            == coordinator.preview_raster_scale
        )

        # The user releases: the interaction ends without another intent, and
        # the bounded settle window restores the ceiling on the same pump.
        clock.advance(tuning.settle)
        _run_until(
            driver,
            held,
            lambda: coordinator.preview_raster_scale == ceiling,
            description="idle automatic restore of the monitor ceiling",
        )
        _run_until(
            driver,
            held,
            lambda: preview.displayed_frame_size()
            == _raster_size(ceiling),
            description="clear picture of the restored ceiling",
        )
        # The pump stops again: no wakeup outlives the interaction.
        assert controller.timer_active is False
        assert coordinator.quality_settle_pending is False
        observed = session.observe()
        assert observed.state.is_dirty is False
        canvas = coordinator.state.video_request.canvas
        assert (canvas.width_pixels, canvas.height_pixels) == _CANVAS
    finally:
        held.close()
        coordinator._clock = original_clock
        window.close()
        driver.process_events()


def test_monitor_zoom_republishes_the_physical_pixels_of_the_canvas(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """The monitor geometry feeds the automatic ceiling through its real control.

    Zooming the Program Monitor changes the rectangle the canvas is drawn in, so
    the physical pixel report (canvas rect x DPR) and therefore the automatic
    ceiling must follow the real zoom control of the compositing editor. A
    manual tier stays exactly where the user put it, and one geometry publishes
    once instead of repeating on every paint.
    """

    window, driver, preview, _runtime, preview_runtime, session = _open_preview(
        qapp,
        tmp_path,
        project_file=_admitted_preview_project(tmp_path),
    )
    coordinator = preview_runtime.coordinator
    panel = preview_runtime.panel
    publications: list[tuple[int, int]] = []
    panel.monitor_display_pixels_changed.connect(
        lambda width, height: publications.append((int(width), int(height)))
    )
    try:
        # The zoom control belongs to the Clip compositing editor.
        timeline = driver.timeline()
        timeline.select_clip("clip-quality")
        driver.wait_for(
            lambda: preview.composition_frame_visible(),
            description="composition editor of the selected video Clip",
            timeout_ms=15_000,
        )

        assert preview.preview_quality() == "auto"
        fitted = panel.monitor_display_pixels()
        assert fitted is not None and fitted[0] > 0 and fitted[1] > 0
        fitted_ceiling = _expected_ceiling(fitted)
        if fitted_ceiling == Fraction(1, 4):
            pytest.skip("the fixture monitor is already at the coarsest tier")

        # Zoom out: the canvas is drawn in a smaller rectangle, so the automatic
        # ceiling drops and the delivered raster follows it.
        preview.set_monitor_zoom(0.5)
        driver.wait_for(
            lambda: panel.monitor_display_pixels() != fitted,
            description="monitor pixel report of the zoomed-out canvas",
            observe=panel.monitor_display_pixels,
            timeout_ms=15_000,
        )
        zoomed_out = panel.monitor_display_pixels()
        assert zoomed_out is not None and zoomed_out[0] < fitted[0]
        zoomed_out_ceiling = _expected_ceiling(zoomed_out)
        assert zoomed_out_ceiling < fitted_ceiling
        assert coordinator.preview_raster_scale == zoomed_out_ceiling
        driver.wait_for(
            lambda: preview.displayed_frame_size()
            == _raster_size(zoomed_out_ceiling),
            description="delivered raster of the zoomed-out ceiling",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )
        assert (
            coordinator.state.video_request.raster_scale == zoomed_out_ceiling
        )

        # Zoom in past the full raster: the ceiling is the canonical canvas.
        preview.set_monitor_zoom(2.0)
        driver.wait_for(
            lambda: _is_larger(panel.monitor_display_pixels(), fitted),
            description="monitor pixel report of the enlarged canvas",
            observe=panel.monitor_display_pixels,
            timeout_ms=15_000,
        )
        assert coordinator.preview_raster_scale == Fraction(1)
        driver.wait_for(
            lambda: preview.displayed_frame_size() == _CANVAS,
            description="canonical raster of the enlarged canvas",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )

        # Returning to Fit restores the exact pixels and the exact ceiling.
        preview.set_monitor_zoom(1.0)
        driver.wait_for(
            lambda: panel.monitor_display_pixels() == fitted,
            description="monitor pixel report after returning to Fit",
            observe=panel.monitor_display_pixels,
            timeout_ms=15_000,
        )
        assert coordinator.preview_raster_scale == fitted_ceiling
        driver.wait_for(
            lambda: preview.displayed_frame_size()
            == _raster_size(fitted_ceiling),
            description="delivered raster after returning to Fit",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )

        # A settled geometry publishes once: no repaint, no endless re-emit.
        settled = len(publications)
        driver.process_events()
        time.sleep(0.05)
        driver.process_events()
        assert len(publications) == settled
        # One distinct geometry per zoom step, never the same value twice in a
        # row (the dedupe) and never a repeat of the previous report.
        assert all(
            left != right
            for left, right in zip(publications, publications[1:])
        )

        # A manual tier is stable: the same zoom cannot move it.
        preview.select_preview_quality("half")
        driver.wait_for(
            lambda: preview.displayed_frame_size() == (960, 540),
            description="manual half raster",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )
        preview.set_monitor_zoom(0.5)
        driver.process_events()
        time.sleep(0.05)
        driver.process_events()
        assert coordinator.preview_raster_scale == Fraction(1, 2)
        assert preview.displayed_frame_size() == (960, 540)

        observed = session.observe()
        assert observed.state.is_dirty is False
        canvas = coordinator.state.video_request.canvas
        assert (canvas.width_pixels, canvas.height_pixels) == _CANVAS
    finally:
        window.close()
        driver.process_events()




def _is_smaller(
    pixels: tuple[int, int] | None,
    reference: tuple[int, int],
) -> bool:
    return (
        pixels is not None
        and pixels[0] < reference[0]
        and pixels[1] < reference[1]
    )


def test_the_window_geometry_raises_the_ceiling_but_never_the_tier(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """A bigger monitor raises the ceiling only, and a smaller one is obeyed.

    The real Workspace, Program Monitor and Preview runtime run the whole path:
    the monitor reports the physical pixels it draws, the automatic ceiling
    follows them, and while the Preview is playing a *larger* report changes
    nothing but the ceiling.  Growing the window is not evidence that the
    machine got faster.  The monitor's own display cost is measured on the same
    real path and reaches the owning policy with the identity of the frame it
    was measured for.
    """

    window, driver, preview, _runtime, preview_runtime, session = _open_preview(
        qapp, tmp_path
    )
    coordinator = preview_runtime.coordinator
    panel = preview_runtime.panel
    observed_costs: list[object] = []
    forward_cost = coordinator.observe_preview_display_cost

    def _record(cost: object) -> None:
        observed_costs.append(cost)
        forward_cost(cost)

    coordinator.observe_preview_display_cost = _record
    try:
        # The monitor measures every accepted frame it turns into pixels,
        # and the runtime hands that measurement to the owning policy with
        # the frame's complete identity.
        preview.seek_to_time(Time.frames(3, _EDIT_RATE))
        driver.wait_for(
            lambda: observed_costs
            and coordinator.state.video_time == Time.frames(3, _EDIT_RATE),
            description="a measured display cost of an accepted frame",
            observe=lambda: len(observed_costs),
            timeout_ms=15_000,
        )
        monitor_pixels = panel.monitor_display_pixels()
        assert monitor_pixels is not None
        assert {
            (report.generation, report.canvas_pixels)
            for report in observed_costs
        } >= {(coordinator.state.generation, monitor_pixels)}

        # Idle: the automatic tier *is* the ceiling of the current geometry, and
        # a smaller monitor is obeyed at once.
        window.resize(760, 620)
        driver.wait_for(
            lambda: _is_smaller(panel.monitor_display_pixels(), (900, 700)),
            description="physical pixels of the small monitor",
            observe=panel.monitor_display_pixels,
            timeout_ms=15_000,
        )
        small_pixels = panel.monitor_display_pixels()
        assert small_pixels is not None
        small_ceiling = _expected_ceiling(small_pixels)
        assert small_ceiling < Fraction(1)
        driver.wait_for(
            lambda: coordinator.preview_raster_scale == small_ceiling,
            description="automatic tier of the small monitor",
            observe=lambda: coordinator.preview_raster_scale,
            timeout_ms=15_000,
        )

        # Playing with the transport frozen: the geometry report changes the
        # ceiling, and only the ceiling. No delivery can arrive, so there is no
        # evidence window at all - and a larger window must still not upgrade.
        clock, original_clock = _freeze_clock(coordinator)
        try:
            preview.click_play()
            preview.wait_for_playing(True)
            window.resize(1_920, 1_080)
            driver.wait_for(
                lambda: _is_smaller(
                    small_pixels, panel.monitor_display_pixels()
                ),
                description="physical pixels of the enlarged monitor",
                observe=panel.monitor_display_pixels,
                timeout_ms=15_000,
            )
            enlarged_ceiling = _expected_ceiling(
                panel.monitor_display_pixels()
            )
            assert enlarged_ceiling > small_ceiling
            driver.wait_for(
                lambda: (
                    coordinator._auto_quality.base_scale == enlarged_ceiling
                ),
                description="automatic ceiling of the enlarged monitor",
                observe=lambda: coordinator._auto_quality.base_scale,
                timeout_ms=15_000,
            )
            assert coordinator.preview_raster_scale == small_ceiling, (
                "a larger display must not upgrade the tier by itself"
            )
            # The accepted picture is retained through the whole change.
            assert preview.has_preview_image()

            # Restoring the window lowers the ceiling again; the tier can never
            # sit above it.
            window.resize(760, 620)
            driver.wait_for(
                lambda: (
                    coordinator._auto_quality.base_scale == small_ceiling
                ),
                description="automatic ceiling of the restored monitor",
                observe=lambda: coordinator._auto_quality.base_scale,
                timeout_ms=15_000,
            )
            assert coordinator.preview_raster_scale == small_ceiling
            assert preview.has_preview_image()
        finally:
            coordinator._clock = original_clock

        observed = session.observe()
        assert observed.state.is_dirty is False
        assert not observed.editing.history.can_undo
        assert not observed.editing.history.can_redo
        canvas = coordinator.state.video_request.canvas
        assert (canvas.width_pixels, canvas.height_pixels) == _CANVAS
    finally:
        window.close()
        driver.process_events()


def test_a_closed_tab_ignores_late_display_costs(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """A monitor measurement arriving after close has no owner and no effect."""

    window, driver, preview, _runtime, preview_runtime, _session = _open_preview(
        qapp, tmp_path
    )
    coordinator = preview_runtime.coordinator
    panel = preview_runtime.panel
    frame = coordinator.state.frame
    assert frame is not None
    report = PreviewDisplayCost(
        generation=frame.generation,
        clip_id=frame.clip_id,
        presentation_time=frame.presentation_time,
        raster_scale=frame.raster_scale,
        canvas_pixels=panel.monitor_display_pixels() or (1, 1),
        cost=Time(1, 20),
    )
    window.close()
    driver.process_events()
    assert preview_runtime.is_closed
    # The runtime is closed, so its coordinator no longer accepts the report.
    coordinator.observe_preview_display_cost(report)
    assert coordinator._auto_quality._pending_delivery is None
