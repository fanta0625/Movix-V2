"""FXK-UC-003: a canvas batch gesture repaints the real accepted Program frame.

Owner: ``movix.ui.qt``. These tests use the real fixture media, the formal
Workspace Program canvas and the shared native compositor. They prove that

* the multi-target monitor draft published by one shared-boundary drag reaches
  the accepted Program picture (two Clips move in the same real frame),
* the draft never touches Project, history, dirty or revision,
* the release commits exactly one transaction, and
* Undo restores the accepted pixels.

Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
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
    reason="PySide6, PyAV, and the native media module are required for Preview pixels",
)

from movix.core import (  # noqa: E402
    Clip,
    ClipBlendMode,
    ClipCompositing,
    ClipTransform,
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
    create_project_semantic_snapshot,
)
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    probe_local_media,
)
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.composite import video_element  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_preview_graphics_pixels import (  # noqa: E402
    _pixel,
    _raw,
)

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA_NAME = "preview_25fps.mp4"
_ASSET_ID = "asset-batch-transform"
_STREAM_ID = "video-batch-transform"
# The 160x96 fixture source is drawn at its original size; these two Clips are
# placed side by side so each one owns its own sample point.
_FIRST_POINT = (560, 540)
_SECOND_POINT = (1_360, 540)
_POINTS = (_FIRST_POINT, _SECOND_POINT)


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


def _placed(offset: Fraction) -> ClipCompositing:
    return ClipCompositing(
        transform=ClipTransform(
            position_x=offset,
            position_y=Fraction(0),
            scale=Fraction(1),
            rotation_degrees_cw=Fraction(0),
        ),
        blend_mode=ClipBlendMode.NORMAL,
    )


def _clip(stream_id: str, clip_id: str, offset: Fraction) -> Clip:
    element_id = f"{clip_id}-video"
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        elements=(
            video_element(
                element_id,
                _ASSET_ID,
                stream_id,
                duration=Time.seconds(1),
            ),
        ),
        primary_element_id=element_id,
        compositing=_placed(offset),
    )


def _derived_project(directory: Path, *, name: str) -> Path:
    media = directory / _MEDIA_NAME
    shutil.copy2(_FIXTURES / _MEDIA_NAME, media)
    stat = media.stat()
    probe = probe_local_media(
        media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Batch transform pixels",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=_ASSET_ID,
        name="Batch media",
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
    editor.add_track(track_id="v2", name="V2", kind=TrackKind.MEDIA)
    editor.insert_clip("v1", _clip(_STREAM_ID, "clip-a", Fraction(-400)))
    editor.insert_clip("v2", _clip(_STREAM_ID, "clip-b", Fraction(400)))
    target = directory / name
    project.save_json(target)
    return target


def _samples(preview: Any, points: tuple[tuple[int, int], ...]) -> tuple | None:
    frame = preview.root.qt_av_frame
    if frame is None or getattr(frame, "image", None) is None:
        return None
    try:
        raw = _raw(frame)
    except Exception:  # pragma: no cover - frame not ready for sampling
        return None
    if len(raw) < 1_920 * 1_080 * 3:
        return None
    return tuple(_pixel(raw, x, y) for x, y in points)


def _open(window: WorkspaceWindow, driver: WorkspaceDriver, project: Path):
    window.resize(1_920, 1_080)
    assert window.open_project(project) is not None
    window.show()
    driver.process_events()
    preview = driver.preview()
    preview.use_canonical_preview_raster()
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == (1_920, 1_080),
        description="initial accepted Program frame at the fixture canvas",
        timeout_ms=30_000,
    )
    driver.wait_for(
        lambda: preview.canvas_selection_projection() is not None
        and len(preview.canvas_selection_projection().objects) == 2,
        description="both canvas objects to be published",
        observe=lambda: len(
            preview.canvas_selection_projection().objects
        ),
        timeout_ms=30_000,
    )
    driver.wait_for(
        lambda: _samples(preview, _POINTS) is not None,
        description="accepted Program frame pixels",
        observe=lambda: _samples(preview, _POINTS),
        timeout_ms=30_000,
    )
    return preview


def test_batch_draft_repaints_both_layers_and_commits_once(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="batch-draft.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project)
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        accepted = _samples(preview, _POINTS)
        assert accepted is not None
        # Both Clips really paint their own picture at their own point.
        assert accepted[0] != (0, 0, 0)
        assert accepted[1] != (0, 0, 0)
        accepted_snapshot = create_project_semantic_snapshot(
            session.observe().project
        )
        baseline = session.observe()

        # Select both through the canvas, then drag the shared boundary.
        preview.click_canvas_object("clip-a")
        driver.wait_for(
            lambda: driver.timeline().selected_clip_ids() == ("clip-a",),
            description="one canvas click to select the first object",
            observe=driver.timeline().selected_clip_ids,
        )
        preview.click_canvas_object("clip-b", shift=True)
        driver.wait_for(
            lambda: len(driver.timeline().selected_clip_ids()) == 2,
            description="Shift click to add the second object",
            observe=driver.timeline().selected_clip_ids,
        )
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )
        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 120, center[1])
        driver.wait_for(
            lambda: _samples(preview, _POINTS) not in (None, accepted),
            description="the batch draft to repaint the accepted Program frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        drafted = _samples(preview, _POINTS)
        assert drafted is not None
        # Both members moved: each sample point now shows a different picture.
        assert drafted[0] != accepted[0]
        assert drafted[1] != accepted[1]
        # The draft is monitor state only.
        during = session.observe()
        assert create_project_semantic_snapshot(during.project) == (
            accepted_snapshot
        )
        assert during.editing == baseline.editing
        assert during.state.project_revision == baseline.state.project_revision

        preview.release_canvas_pointer(center[0] + 120, center[1])
        driver.wait_for(
            lambda: session.observe().state.project_revision
            == baseline.state.project_revision + 1,
            description="one batch transaction to commit",
            observe=lambda: session.observe().state.project_revision,
        )
        committed = session.observe()
        assert committed.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        driver.wait_for(
            lambda: _samples(preview, _POINTS) is not None,
            description="the committed Program frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        # The committed picture is the picture the draft already showed.
        assert _samples(preview, _POINTS) == drafted

        # One Undo restores the accepted picture and the accepted Project.
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: _samples(preview, _POINTS) == accepted,
            description="one Undo to restore the accepted Program frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        assert create_project_semantic_snapshot(
            session.observe().project
        ) == accepted_snapshot
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
