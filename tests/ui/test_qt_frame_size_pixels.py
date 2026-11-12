"""Preview and Export draw the same fitted picture.

Owner: ``movix.ui.qt`` / ``movix.export``. The frame-size default and the
explicit fit/fill operations are Clip-owned Transform values, so the accepted
Program frame and the exported file must show the identical composition: same
letterbox margins, same picture edges.

The test drives the real Workspace Inspector entries, samples the accepted
Program ``QImage`` and then exports the very same Project through the real PyAV
backend. Offscreen passing is regression evidence only, not physical GUI/DPI
acceptance.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path
import shutil
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for pixels",
)

import av  # noqa: E402

from movix.app import ClipFitMode  # noqa: E402
from movix.core import (  # noqa: E402
    Clip,
    ClipCompositing,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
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
    ProjectDocumentContext,
    Time,
    TimeRange,
    TrackKind,
    VideoColorInterpretation,
)
from movix.core._project_codec import project_from_bytes  # noqa: E402
from movix.export import (  # noqa: E402
    ExportBackendRequest,
    ExportPresetId,
    LIBX264_REFERENCE_V1,
    STANDARD_H264_SDR_V1,
    observe_local_file,
    resolve_encoding_spec,
    export_with_pyav,
)
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    probe_local_media,
)
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.export.support import build_test_export_plan  # noqa: E402
from tests.ui.support.composite import video_element  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA_NAME = "preview_25fps.mp4"
_ASSET_ID = "asset-frame-size-pixels"
_STREAM_ID = "video-frame-size-pixels"
_CLIP_ID = "clip-frame-size-pixels"
_CANVAS = (1_920, 1_080)
_PICTURE_BAND_Y = 540
# The picture is 160x96. Fit keeps the whole picture: 11.25x -> 1800x1080, so
# columns 60..1859 belong to it and the outer 60px are letterbox.
_FIT_LEFT_EDGE = 60
_FIT_RIGHT_EDGE = 1_860
_SAMPLE_TIME = Time.frames(5, FrameRate(25))


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _file_identity(stat_result: os.stat_result) -> str | None:
    device = getattr(stat_result, "st_dev", None)
    inode = getattr(stat_result, "st_ino", None)
    if (
        isinstance(device, bool)
        or not isinstance(device, int)
        or isinstance(inode, bool)
        or not isinstance(inode, int)
    ):
        return None
    return f"{device}:{inode}"


def _project(
    directory: Path,
    *,
    media_name: str = _MEDIA_NAME,
    transform=None,
    effects=(),
) -> Path:
    media = directory / media_name
    shutil.copy2(_FIXTURES / media_name, media)
    stat = media.stat()
    probe = probe_local_media(
        media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Frame size pixels",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=_ASSET_ID,
        name="Frame size media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media.resolve()).replace(os.sep, "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={0: _STREAM_ID},
        confirmed_stream_ids=(_STREAM_ID,),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id=_ASSET_ID,
            stream_id=asset.get_stream(_STREAM_ID).id,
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
            id=_CLIP_ID,
            name=_CLIP_ID,
            timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
            elements=(
                video_element(
                    f"{_CLIP_ID}-video",
                    _ASSET_ID,
                    _STREAM_ID,
                    duration=Time.seconds(2),
                ),
            ),
            primary_element_id=f"{_CLIP_ID}-video",
            compositing=(
                ClipCompositing()
                if transform is None
                else ClipCompositing(transform=transform)
            ),
            effects=effects,
        ),
    )
    target = directory / "frame-size-pixels.movix.json"
    project.save_json(target)
    return target


def _open(window: WorkspaceWindow, driver: WorkspaceDriver, path: Path):
    window.resize(1_920, 1_080)
    assert window.open_project(path) is not None
    window.show()
    driver.process_events()
    preview = driver.preview()
    preview.use_canonical_preview_raster()
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == _CANVAS,
        description="accepted Program frame at the fixture canvas",
        timeout_ms=30_000,
    )
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
    )
    timeline.select_clip(_CLIP_ID)
    driver.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame for the selected Clip",
    )
    return preview


def _accepted_frame(driver: WorkspaceDriver, preview: Any):
    preview.seek_to_time(_SAMPLE_TIME)
    driver.wait_for(
        lambda: preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == _SAMPLE_TIME,
        description=f"accepted Program frame at {_SAMPLE_TIME}",
        timeout_ms=30_000,
    )
    return preview.root.qt_av_frame


def _raw(frame: Any) -> bytes:
    from PySide6.QtGui import QImage

    image = frame.image
    if image.format() != QImage.Format.Format_RGB888:
        image = image.convertToFormat(QImage.Format.Format_RGB888)
    return image.constBits().tobytes()


def _pixel(raw: bytes, x: int, y: int) -> tuple[int, int, int]:
    offset = (y * _CANVAS[0] + x) * 3
    return raw[offset], raw[offset + 1], raw[offset + 2]


def _row_span(raw: bytes, *, y: int) -> tuple[int, int] | None:
    """Return the non-black column span of one row, or ``None`` if all black."""

    first: int | None = None
    last: int | None = None
    for x in range(_CANVAS[0]):
        red, green, blue = _pixel(raw, x, y)
        if red + green + blue > 12:
            if first is None:
                first = x
            last = x
    if first is None or last is None:
        return None
    return first, last


def _export(project_file: Path, target: Path) -> tuple[bytes, int]:
    context = ProjectDocumentContext(
        _flavor(), str(project_file.resolve()).replace("\\", "/")
    )
    project = project_from_bytes(
        project_file.read_bytes(), source_context=context
    )
    plan = build_test_export_plan(
        project,
        project.timeline.id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    spec = resolve_encoding_spec(
        plan, STANDARD_H264_SDR_V1, LIBX264_REFERENCE_V1
    )
    request = ExportBackendRequest(
        job_id="frame-size-pixels",
        plan=plan,
        spec=spec,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )
    exported = export_with_pyav(request)
    assert exported.target_path == str(target)
    with av.open(str(target)) as container:
        frames = list(container.decode(container.streams.video[0]))
    index = round(
        _SAMPLE_TIME.to_fraction() * 25
    )
    frame = frames[index].reformat(format="rgb24")
    plane = frame.planes[0]
    raw = bytes(plane)
    line_size = int(plane.line_size)
    if line_size != _CANVAS[0] * 3:
        raw = b"".join(
            raw[y * line_size : y * line_size + _CANVAS[0] * 3]
            for y in range(_CANVAS[1])
        )
    return raw, frame.width


def _close(window: WorkspaceWindow, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


# ---------------------------------------------------------------------------
# Rotated Fill: the picture itself must cover the canvas, corner by corner
# ---------------------------------------------------------------------------

# ``av_sync_preview.mp4`` paints one solid colour for the whole frame between
# the per-second flashes, so a non-black corner sample proves coverage without
# guessing where the fixture's internal dark bands are.
_ROTATED_FILL_MEDIA = "av_sync_preview.mp4"
_SOLID_TIME = Time.frames(12, FrameRate(25))
_CORNER_INSET = 24


def _corner_points() -> tuple[tuple[int, int], ...]:
    inset = _CORNER_INSET
    width, height = _CANVAS
    return (
        (inset, inset),
        (width - 1 - inset, inset),
        (width - 1 - inset, height - 1 - inset),
        (inset, height - 1 - inset),
        (width // 2, height // 2),
    )


def _is_black(pixel: tuple[int, int, int]) -> bool:
    return sum(pixel) <= 12


def _corner_samples(preview: Any) -> tuple[tuple[int, int, int], ...] | None:
    """Sample the four canvas corners and the center of the accepted frame."""

    frame = preview.root.qt_av_frame
    if frame is None or getattr(frame, "image", None) is None:
        return None
    raw = _raw(frame)
    return tuple(_pixel(raw, x, y) for x, y in _corner_points())


def _all_corners_covered(samples: Any) -> bool:
    return samples is not None and not any(
        _is_black(pixel) for pixel in samples
    )


def _accepted_at(preview: Any, at: Time) -> bool:
    """Whether the accepted Program picture is the demanded instant.

    A superseded picture keeps its own Program time, so a corner that merely is
    not black can still belong to the previous demand (the fixture flashes
    white on a whole second).
    """

    frame = preview.root.qt_av_frame
    return (
        frame is not None
        and frame.request.timeline_time == at
    )


def test_rotated_fill_covers_every_canvas_corner_in_preview_and_export(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A 45 degree Fill shows picture at all four corners, in both consumers."""

    project_file = _project(
        tmp_path,
        media_name=_ROTATED_FILL_MEDIA,
        transform=ClipTransform(rotation_degrees_cw=Fraction(45)),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project_file)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FILL),
            description="frame-size entries to become available",
        )
        preview.click_frame_size(ClipFitMode.FILL)
        driver.wait_for(
            lambda: preview.compositing_scale_text()
            == f"{_rotated_fill_scale().numerator}"
            f"/{_rotated_fill_scale().denominator}",
            description="Inspector projecting the rotated covering scale",
            timeout_ms=20_000,
        )
        preview.seek_to_time(_SOLID_TIME)
        driver.wait_for(
            lambda: _accepted_at(preview, _SOLID_TIME)
            and _all_corners_covered(_corner_samples(preview)),
            description=(
                "accepted Program frame at the solid instant showing the "
                "rotated picture at every canvas corner"
            ),
            observe=lambda: _corner_samples(preview),
            timeout_ms=30_000,
        )
        accepted = _raw(preview.root.qt_av_frame)
        samples = tuple(
            _pixel(accepted, x, y) for x, y in _corner_points()
        )
        # Every canvas corner is picture pixels, not program black.
        assert [pixel for pixel in samples if _is_black(pixel)] == [], samples
        # The source is one solid colour here, so all five samples agree; a
        # letterboxed or partially covered canvas would break that.
        reference = samples[-1]
        for pixel in samples:
            assert abs(pixel[0] - reference[0]) <= 6
            assert abs(pixel[1] - reference[1]) <= 6
            assert abs(pixel[2] - reference[2]) <= 6
            assert abs(sum(pixel) - sum(reference)) <= 18

        driver.save_current_project()
        driver.wait_for(
            lambda: not window.workspace.observe().tabs[0].is_dirty,
            description="the project to become clean after Save",
        )
        exported, _width = _export(project_file, tmp_path / "rotated-fill.mp4")
        exported_samples = tuple(
            _pixel(exported, x, y) for x, y in _corner_points()
        )
        assert [
            pixel for pixel in exported_samples if _is_black(pixel)
        ] == [], exported_samples
        # Preview and Export draw the same composition: the corner pixels match
        # within encoder tolerance.
        for exported_pixel, preview_pixel in zip(
            exported_samples, samples
        ):
            for channel in range(3):
                assert abs(exported_pixel[channel] - preview_pixel[channel]) <= 10
    finally:
        from tests.ui.support.semantic import close_workspace_preview_runtimes

        close_workspace_preview_runtimes(window)
        _close(window, qt_application)


def _rotated_fill_scale() -> Fraction:
    """Scale the repaired Fill selects for 160x96 at 45 degrees on 1920x1080."""

    ratio = max(
        (1_920 + 1_080) * (2 ** 0.5) / 2 / 160,
        (1_920 + 1_080) * (2 ** 0.5) / 2 / 96,
    )
    from movix.app.batch_transform import _covering_ratio

    return _covering_ratio(ratio)


def test_rotated_fill_keeps_crop_and_covers_the_canvas(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Crop narrows the covered picture; the corners are still picture pixels."""

    crop = ClipEffect(
        "crop-rotated",
        ClipEffectKind.CROP,
        params=CropEffectParams(right=Fraction(1, 2)),
    )
    project_file = _project(
        tmp_path,
        media_name=_ROTATED_FILL_MEDIA,
        transform=ClipTransform(rotation_degrees_cw=Fraction(30)),
        effects=(crop,),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project_file)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FILL),
            description="frame-size entries to become available",
        )
        preview.click_frame_size(ClipFitMode.FILL)
        driver.wait_for(
            lambda: preview.compositing_scale_text() != "1",
            description="Inspector projecting the covering scale",
            timeout_ms=20_000,
        )
        session = _session(window)
        placed = session.observe().project.timeline.clips[0]
        assert placed.compositing.transform.rotation_degrees_cw == Fraction(30)
        assert placed.effects == (crop,)
        preview.seek_to_time(_SOLID_TIME)
        driver.wait_for(
            lambda: _all_corners_covered(_corner_samples(preview)),
            description=(
                "accepted Program frame showing the cropped rotated picture at "
                "every canvas corner"
            ),
            observe=lambda: _corner_samples(preview),
            timeout_ms=30_000,
        )
        accepted = _raw(preview.root.qt_av_frame)
        samples = tuple(
            _pixel(accepted, x, y) for x, y in _corner_points()
        )
        assert [pixel for pixel in samples if _is_black(pixel)] == [], samples
    finally:
        from tests.ui.support.semantic import close_workspace_preview_runtimes

        close_workspace_preview_runtimes(window)
        _close(window, qt_application)


class _HeldPreviewAdmissions:
    """Hold Preview observation deliveries at the production owner port.

    A committed frame-size change re-admits the Program through the media
    observation owner. Holding that one continuation makes the pending window
    deterministic, so a test can observe the invalidation and deliver the
    admissions in a controlled (including superseded) order. The real owner,
    the real batch plan and the real delivery values are unchanged: only the
    arrival order is controlled.
    """

    def __init__(self, owner: object) -> None:
        self._owner = owner
        self._original = owner.subscribe_batch
        self._armed = False
        self._held: list[Any] = []
        owner.subscribe_batch = self._subscribe

    def arm(self) -> None:
        """Hold the next Preview admission that subscribes a batch."""

        self._armed = True

    def _subscribe(self, request: object, continuation: object) -> object:
        if not self._armed:
            return self._original(request, continuation)
        self._armed = False

        def buffer(delivery: object) -> None:
            self._held.append(lambda: continuation(delivery))

        return self._original(request, buffer)

    @property
    def pending(self) -> int:
        return len(self._held)

    def release(self, index: int = 0) -> None:
        """Deliver one held admission (superseded ones stay discardable)."""

        self._held.pop(index)()

    def restore(self) -> None:
        self._owner.subscribe_batch = self._original


def test_rotated_fill_refresh_never_presents_the_previous_frame(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A committed rotate/fill never reaches the screen as the old picture.

    The frame-size commit invalidates the Preview and re-admits the Program
    through the media observation owner. Holding that delivery makes the two
    failure modes distinguishable and reproducible:

    * "accepted but still showing the old frame" - the previous accepted
      picture must not stay on screen as the state of the new commit;
    * "wrong composed pixels" - once the admission lands, the accepted frame
      must be the covered rotate/fill composition, and a *superseded*
      admission delivered late must never bind its stale Program.

    A seek issued while the commit is still being admitted must not be lost:
    the accepted frame is the seeked Program time with the committed transform,
    and the final Preview and Export must agree.
    """

    project_file = _project(
        tmp_path,
        media_name=_ROTATED_FILL_MEDIA,
        transform=ClipTransform(rotation_degrees_cw=Fraction(45)),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    held = None
    try:
        preview = _open(window, driver, project_file)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FILL),
            description="frame-size entries to become available",
        )
        accepted_before = _corner_samples(preview)
        assert accepted_before is not None
        assert not _all_corners_covered(accepted_before)
        previous_raw = _raw(preview.root.qt_av_frame)

        held = _HeldPreviewAdmissions(
            window.workspace.media_observation_owner
        )

        # (1) Pending window: the old picture is never presented as the new
        # state, and a seek taken while the commit is admitted is not lost.
        held.arm()
        preview.click_frame_size(ClipFitMode.FILL)
        driver.wait_for(
            lambda: held.pending == 1,
            description="the committed Fill to wait for its fresh observation",
            observe=lambda: held.pending,
        )
        driver.wait_for(
            lambda: not preview.has_preview_image()
            and preview.root.qt_av_frame is None,
            description=(
                "the Preview to stop presenting the pre-commit picture while "
                "the committed state is still being admitted"
            ),
        )
        assert _corner_samples(preview) is None

        preview.seek_to_time(_SOLID_TIME)
        held.release()
        driver.wait_for(
            lambda: _all_corners_covered(_corner_samples(preview)),
            description=(
                "the accepted Program frame showing the committed rotated "
                "Fill at every canvas corner"
            ),
            observe=lambda: _corner_samples(preview),
            timeout_ms=30_000,
        )
        filled = _corner_samples(preview)
        assert filled is not None
        assert filled != accepted_before
        assert preview.root.qt_av_frame.request.timeline_time == _SOLID_TIME
        state = preview.root.av_state
        assert state is not None
        assert preview.root.qt_av_frame.frame == state.frame
        assert preview.root.qt_av_frame.frame.generation == state.generation

        # (2) A superseded admission must never bind its stale Program. The
        # older Fit admission is delivered after a newer Fill was committed.
        held.arm()
        preview.click_frame_size(ClipFitMode.FIT)
        driver.wait_for(
            lambda: held.pending == 1,
            description="the committed Fit to wait for its fresh observation",
            observe=lambda: held.pending,
        )
        held.arm()
        preview.click_frame_size(ClipFitMode.FILL)
        driver.wait_for(
            lambda: held.pending == 2,
            description="the superseding Fill to wait for its own observation",
            observe=lambda: held.pending,
        )
        held.release(0)
        for _ in range(30):
            driver.process_events()
        assert _corner_samples(preview) is None
        assert preview.root.qt_av_frame is None

        held.release()
        driver.wait_for(
            lambda: _all_corners_covered(_corner_samples(preview)),
            description=(
                "the current committed Fill after the superseded admission "
                "was delivered late"
            ),
            observe=lambda: _corner_samples(preview),
            timeout_ms=30_000,
        )
        final_raw = _raw(preview.root.qt_av_frame)
        final_samples = tuple(
            _pixel(final_raw, x, y) for x, y in _corner_points()
        )
        assert [
            pixel for pixel in final_samples if _is_black(pixel)
        ] == [], final_samples
        assert final_raw != previous_raw

        # The Export of the same committed state draws the same composition.
        driver.save_current_project()
        driver.wait_for(
            lambda: not window.workspace.observe().tabs[0].is_dirty,
            description="the committed Fill to be saved",
        )
        exported, _width = _export(
            project_file, tmp_path / "rotated-fill-refresh.mp4"
        )
        exported_samples = tuple(
            _pixel(exported, x, y) for x, y in _corner_points()
        )
        assert [
            pixel for pixel in exported_samples if _is_black(pixel)
        ] == [], exported_samples
        for exported_pixel, preview_pixel in zip(
            exported_samples, final_samples
        ):
            for channel in range(3):
                assert (
                    abs(exported_pixel[channel] - preview_pixel[channel]) <= 10
                )
    finally:
        if held is not None:
            held.restore()
        from tests.ui.support.semantic import close_workspace_preview_runtimes

        close_workspace_preview_runtimes(window)
        _close(window, qt_application)


def _session(window: WorkspaceWindow):
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def test_fit_preview_matches_the_exported_composition(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _project(tmp_path)
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project_file)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FIT),
            description="frame-size entries to become available",
        )
        preview.click_frame_size(ClipFitMode.FIT)
        driver.wait_for(
            lambda: preview.compositing_scale_text() == "45/4",
            description="Inspector projecting the fitted scale",
        )
        session = window.workspace.get_project_session(
            tab_id=(tab := next(
                item
                for item in window.workspace.observe().tabs
                if item.is_current
            )).tab_id,
            session_id=tab.session_id,
        )
        assert session.observe().project.timeline.clips[0].compositing.transform.scale == (
            Fraction(45, 4)
        )

        accepted = _raw(_accepted_frame(driver, preview))
        span = _row_span(accepted, y=_PICTURE_BAND_Y)
        assert span is not None
        # The whole picture is visible at 1800px wide, so the non-black span is
        # the fitted picture with only sampler bleed outside its exact edges.
        assert abs(span[0] - _FIT_LEFT_EDGE) <= 8, span
        assert abs(span[1] - (_FIT_RIGHT_EDGE - 1)) <= 8, span
        assert abs((span[1] - span[0] + 1) - 1_800) <= 16, span
        # The letterbox columns areprogram black, and the picture fills the height.
        assert _pixel(accepted, 20, _PICTURE_BAND_Y) == (0, 0, 0)
        assert _pixel(accepted, 1_900, _PICTURE_BAND_Y) == (0, 0, 0)
        assert _row_span(accepted, y=1) is not None
        assert _row_span(accepted, y=_CANVAS[1] - 2) is not None

        driver.save_current_project()
        driver.wait_for(
            lambda: not window.workspace.observe().tabs[0].is_dirty,
            description="the project to become clean after Save",
        )
        exported, width = _export(project_file, tmp_path / "fit.mp4")
        assert width == _CANVAS[0]
        exported_span = _row_span(exported, y=_PICTURE_BAND_Y)
        assert exported_span is not None
        # Preview and Export share the same composition, not just the same scale
        # value: the picture edges agree within encoder tolerance.
        assert abs(exported_span[0] - span[0]) <= 3
        assert abs(exported_span[1] - span[1]) <= 3
        assert _pixel(exported, 20, _PICTURE_BAND_Y) == (0, 0, 0)
        assert _row_span(exported, y=1) is not None
    finally:
        from tests.ui.support.semantic import close_workspace_preview_runtimes

        close_workspace_preview_runtimes(window)
        _close(window, qt_application)


def test_fill_preview_covers_the_canvas_and_matches_the_export(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _project(tmp_path)
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project_file)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FILL),
            description="frame-size entries to become available",
        )
        preview.click_frame_size(ClipFitMode.FILL)
        driver.wait_for(
            lambda: preview.compositing_scale_text() == "12",
            description="Inspector projecting the filled scale",
        )
        accepted = _raw(_accepted_frame(driver, preview))
        span = _row_span(accepted, y=_PICTURE_BAND_Y)
        assert span is not None
        # Fill covers the full canvas width: the former letterbox columns now
        # belong to the (cropped) picture.
        assert span[0] == 0
        assert span[1] == _CANVAS[0] - 1
        assert _pixel(accepted, 20, _PICTURE_BAND_Y) != (0, 0, 0)

        driver.save_current_project()
        driver.wait_for(
            lambda: not window.workspace.observe().tabs[0].is_dirty,
            description="the project to become clean after Save",
        )
        exported, _width = _export(project_file, tmp_path / "fill.mp4")
        exported_span = _row_span(exported, y=_PICTURE_BAND_Y)
        assert exported_span == (0, _CANVAS[0] - 1)
        assert _pixel(exported, 20, _PICTURE_BAND_Y) != (0, 0, 0)
    finally:
        from tests.ui.support.semantic import close_workspace_preview_runtimes

        close_workspace_preview_runtimes(window)
        _close(window, qt_application)


# ---------------------------------------------------------------------------
# Canvas edge snapping: the guides are overlay-only
# ---------------------------------------------------------------------------

#: The core colour of a canvas snap guide (``_PreviewCanvasLabel``).
_SNAP_GUIDE_CORE = (0, 226, 255)
#: The fixture picture is 160x96, so 10x is 1600x960: its left and right
#: boundaries start 160 columns inside the canvas and its top and bottom stay 60
#: rows inside, far outside the 12 pixel exit distance.
_SNAP_SCALE = Fraction(10)
_SNAP_PICTURE_WIDTH = 1_600


def test_snap_guides_stay_out_of_the_program_frame_and_the_export(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _project(
        tmp_path, transform=ClipTransform(scale=_SNAP_SCALE)
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project_file)
        accepted = _raw(_accepted_frame(driver, preview))
        span = _row_span(accepted, y=_PICTURE_BAND_Y)
        assert span is not None
        assert abs(span[0] - 160) <= 8, span
        assert abs(span[1] - (160 + _SNAP_PICTURE_WIDTH - 1)) <= 8, span

        points = preview.composition_frame_points()
        rect = preview.canvas_rect()
        center = (
            sum(point[0] for point in points) / len(points),
            sum(point[1] for point in points) / len(points),
        )
        frame_left = min(point[0] for point in points)
        # Bring the visible left boundary five logical pixels from the canvas
        # left edge and hold the gesture so the guide is on screen.
        dx = (float(rect.left()) - frame_left) + 5.0
        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + dx, center[1])
        assert preview.root.canvas_snap_edges()
        assert preview.root.canvas_snap_guide_lines()
        # The accepted Program frame is byte-identical while the guide is drawn:
        # the overlay never reaches the composited picture.
        assert _raw(preview.root.qt_av_frame) == accepted
        for x in (0, 1, _CANVAS[0] - 1):
            assert (
                _pixel(accepted, x, _PICTURE_BAND_Y) != _SNAP_GUIDE_CORE
            )

        preview.release_canvas_pointer(center[0] + dx, center[1])
        driver.wait_for(
            lambda: preview.root.canvas_snap_edges() == ()
            and window.workspace.observe().tabs[0].is_dirty,
            description="the snapped drag to commit",
        )
        snapped = _raw(_accepted_frame(driver, preview))
        snapped_span = _row_span(snapped, y=_PICTURE_BAND_Y)
        assert snapped_span is not None
        # The picture now starts exactly at the canvas left edge.
        assert snapped_span[0] <= 8, snapped_span
        assert abs(
            (snapped_span[1] - snapped_span[0] + 1) - _SNAP_PICTURE_WIDTH
        ) <= 16, snapped_span

        driver.save_current_project()
        driver.wait_for(
            lambda: not window.workspace.observe().tabs[0].is_dirty,
            description="the snapped Transform to be saved",
        )
        exported, width = _export(project_file, tmp_path / "snap.mp4")
        assert width == _CANVAS[0]
        exported_span = _row_span(exported, y=_PICTURE_BAND_Y)
        assert exported_span is not None
        # Export consumes the same posted Transform, not the overlay: the
        # composition matches the accepted frame and no guide column survives.
        assert abs(exported_span[0] - snapped_span[0]) <= 3
        assert abs(exported_span[1] - snapped_span[1]) <= 3
        for y in range(_CANVAS[1]):
            assert _pixel(exported, 0, y) != _SNAP_GUIDE_CORE
    finally:
        from tests.ui.support.semantic import close_workspace_preview_runtimes

        close_workspace_preview_runtimes(window)
        _close(window, qt_application)
