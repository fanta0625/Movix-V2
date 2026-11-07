"""Uncommitted parameter drafts change the real accepted Program frame.

Owner: ``movix.ui.qt``. These tests drive the formal Workspace Program Monitor
and Inspector sliders through the semantic Drivers and assert on the accepted
``QImage`` produced by the shared native compositor:

* dragging Clip Opacity / Scale repaints the real Program frame before the
  field's single commit, Escape restores the accepted frame, and release
  commits exactly one transaction;
* dragging one accepted Crop entry parameter repaints the real frame and never
  touches the Project until the release;
* dragging a static mask slider repaints the real frame while the mask keeps its
  composite ``Set Mask`` boundary;
* while a draft is on screen, Save/Reopen and history stay at the accepted
  values.

Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import json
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
    BlurEffectParams,
    ClipEffect,
    ClipEffectKind,
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    CropEffectParams,
    EffectMask,
    EffectMaskShape,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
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
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_preview_graphics_pixels import (  # noqa: E402
    _pixel,
    _raw,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA_NAME = "preview_25fps.mp4"
_OVERLAY_CLIP = "clip-overlay"
_ASSET_ID = "asset-monitor-draft"
_STREAM_ID = "video-monitor-draft"
# Inside both the base Clip and the upper overlay Clip of the fixture.
_SAMPLE_TIME = Time.frames(12, FrameRate(25, 1))
# The 160x96 fixture source is shown at its original size, centered on the
# 1920x1080 Program canvas: these points are inside that display region.
_CORNER = (890, 540)
_LEFT = (900, 540)
_RIGHT = (1_020, 540)
_CENTER = (960, 540)
_OPACITY_SLIDER = "movix-preview-opacity-slider"
_SCALE_SLIDER = "movix-preview-transform-scale-slider"
_CROP_LEFT_SLIDER = "movix-effect-crop-left-slider"
_MASK_CENTER_SLIDER = "movix-effect-mask-center-x-slider"


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _file_identity(stat_result: os.stat_result) -> str | None:
    """Return the same lightweight file identity admission observes."""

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


def _derived_project(
    directory: Path,
    *,
    name: str,
    effects: tuple[ClipEffect, ...] = (),
    overlay_only: bool = False,
) -> Path:
    """Build one real-media project with an admitted baseline and color.

    The default fixture stacks an overlay Clip on a base Clip, so a committed
    monitor parameter of the upper Clip really changes the composed pixels.
    ``overlay_only`` drops the base Clip: the Program then has a single layer,
    which is what a test needs when it must prove that a fully keyed-out
    picture shows the canvas itself instead of a lower contribution.

    The compositing editor only binds a Clip whose asset carries an admitted
    ``expected_media_baseline`` (that is where the physical source geometry
    comes from), so the fixture is probed and imported through the production
    media path instead of hand-written JSON.
    """

    media = directory / _MEDIA_NAME
    # copy2 keeps the physical identity (size/mtime) the color interpretation is
    # bound to; copyfile would make the saved decision stale.
    shutil.copy2(_FIXTURES / _MEDIA_NAME, media)
    stat = media.stat()
    probe = probe_local_media(
        media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Monitor draft",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1), ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-monitor-draft",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=_ASSET_ID,
        name="Draft media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(), str(media.resolve()).replace(os.sep, "/"),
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
    stream = asset.get_stream(_STREAM_ID)
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id=_ASSET_ID,
            stream_id=_STREAM_ID,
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
    if not overlay_only:
        editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
        editor.insert_clip(
            "v1",
            _clip(
                stream.id,
                "clip-base",
                start=Time.zero(),
                duration=Time.seconds(Fraction(8, 5)),
            ),
        )
    editor.add_track(track_id="v2", name="V2", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v2",
        _clip(
            stream.id,
            _OVERLAY_CLIP,
            start=Time.seconds(Fraction(1, 5)),
            duration=Time.seconds(Fraction(8, 25)),
            # A different source frame than the base Clip, so a Clip Opacity
            # draft really changes the composed pixels instead of blending two
            # identical layers.
            source_start=Time.seconds(1),
            effects=effects,
        ),
    )
    target = directory / name
    project.save_json(target)
    return target


def _clip(
    stream_id: str,
    clip_id: str,
    *,
    start: Time,
    duration: Time,
    source_start: Time = Time.zero(),
    effects: tuple[ClipEffect, ...] = (),
):
    from movix.core import Clip, ClipCompositing, TimeRange
    from tests.ui.support.composite import video_element

    element_id = f"{clip_id}-video"
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, duration),
        elements=(
            video_element(
                element_id,
                _ASSET_ID,
                stream_id,
                duration=duration,
                source_start=source_start,
            ),
        ),
        primary_element_id=element_id,
        compositing=ClipCompositing(),
        effects=effects,
    )


def _crop_entry() -> ClipEffect:
    return ClipEffect(
        "effect-crop", ClipEffectKind.CROP, CropEffectParams(),
    )


def _blur_with_mask_entry() -> ClipEffect:
    return ClipEffect(
        "effect-blur",
        ClipEffectKind.BLUR,
        BlurEffectParams(Fraction(24)),
        mask=EffectMask(
            shape=EffectMaskShape.RECTANGLE,
            center_x=Fraction(1, 4),
            center_y=Fraction(1, 2),
            width=Fraction(1, 2),
            height=Fraction(1),
            feather=Fraction(0),
            invert=False,
        ),
    )


def _frame_raw(preview: Any) -> bytes | None:
    frame = preview.root.qt_av_frame
    if frame is None or getattr(frame, "image", None) is None:
        return None
    try:
        raw = _raw(frame)
    except Exception:  # pragma: no cover - frame not ready for sampling
        return None
    if len(raw) < 1_920 * 1_080 * 3:
        return None
    return raw


def _samples(preview: Any, points: tuple[tuple[int, int], ...]) -> tuple | None:
    raw = _frame_raw(preview)
    if raw is None:
        return None
    return tuple(_pixel(raw, x, y) for x, y in points)


def _open(window: WorkspaceWindow, driver: WorkspaceDriver, project: Path):
    window.resize(1_920, 1_080)
    assert window.open_project(project) is not None
    window.show()
    driver.process_events()
    preview = driver.preview()
    preview.use_canonical_preview_raster()
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered Timeline tracks to appear",
    )
    # The first layout pass can leave the viewport zoomed far out, which makes a
    # short fixture Clip a few pixels wide. Reset to 1x before driving the mouse.
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1):
        timeline.root._propose_horizontal_scale(Fraction(1))
        driver.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale
            == Fraction(1),
            description="1x Timeline horizontal scale",
        )
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == (1_920, 1_080),
        description="initial accepted Program frame at the fixture canvas",
        timeout_ms=30_000,
    )
    timeline.select_clip(_OVERLAY_CLIP)
    driver.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame to appear for the selected Clip",
        observe=preview.composition_frame_visible,
    )
    preview.seek_to_time(_SAMPLE_TIME)
    driver.wait_for(
        lambda: _samples(preview, (_CORNER, _LEFT, _RIGHT)) is not None
        and preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == _SAMPLE_TIME,
        description="accepted Program frame at the sample time",
        observe=lambda: _samples(preview, (_CORNER,)),
        timeout_ms=30_000,
    )
    return preview


def _wait_for_change(
    driver: WorkspaceDriver,
    preview: Any,
    accepted: tuple,
    *,
    points: tuple[tuple[int, int], ...],
) -> tuple:
    driver.wait_for(
        lambda: _samples(preview, points) not in (None, accepted),
        description="the monitor draft to repaint the Program frame",
        observe=lambda: _samples(preview, points),
        timeout_ms=30_000,
    )
    changed = _samples(preview, points)
    assert changed is not None
    return changed


def _wait_for_restore(
    driver: WorkspaceDriver,
    preview: Any,
    accepted: tuple,
    *,
    points: tuple[tuple[int, int], ...],
) -> None:
    driver.wait_for(
        lambda: _samples(preview, points) == accepted,
        description="the accepted Program frame to come back",
        observe=lambda: _samples(preview, points),
        timeout_ms=30_000,
    )


def test_opacity_draft_repaints_then_commits_once(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="opacity-draft.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_CENTER, _LEFT)
    try:
        preview = _open(window, driver, project)
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        accepted = _samples(preview, points)
        assert accepted is not None
        assert accepted[0] != (0, 0, 0)
        accepted_snapshot = create_project_semantic_snapshot(before.project)

        driver.open_inspector_page("video")
        driver.press_slider(_OPACITY_SLIDER)
        driver.move_slider(_OPACITY_SLIDER, fraction=0.3)
        drafted = _wait_for_change(
            driver, preview, accepted, points=points
        )
        # The draft is monitor state only: not Project, history or dirty.
        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == (
            accepted_snapshot
        )
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert after.state.is_dirty is False
        assert after.project.timeline.get_clip(
            _OVERLAY_CLIP
        ).compositing.opacity == Fraction(1)

        # Saving while the draft is on screen persists the accepted values.
        driver.save_current_project()
        driver.process_events()
        stored = json.loads(Path(project).read_text(encoding="utf-8"))
        stored_opacity = next(
            item["compositing"]["opacity"]
            for item in stored["timeline"]["tracks"][1]["items"]
        )
        assert stored_opacity == {"numerator": 1, "denominator": 1}

        # Escape restores the accepted frame and commits nothing.
        driver.escape_slider_drag(_OPACITY_SLIDER)
        _wait_for_restore(driver, preview, accepted, points=points)
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )

        # Release commits exactly one transaction and keeps the drafted frame.
        driver.press_slider(_OPACITY_SLIDER)
        driver.move_slider(_OPACITY_SLIDER, fraction=0.3)
        _wait_for_change(driver, preview, accepted, points=points)
        driver.release_slider(_OPACITY_SLIDER, fraction=0.3)
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count
            == before.editing.history.entry_count + 1,
            description="opacity release to commit exactly one transaction",
        )
        committed = session.observe().project.timeline.get_clip(
            _OVERLAY_CLIP
        ).compositing.opacity
        assert committed < Fraction(1)
        _wait_for_restore(driver, preview, drafted, points=points)

        # Undo returns to the accepted frame through the same monitor path.
        driver.press_undo_shortcut()
        _wait_for_restore(driver, preview, accepted, points=points)
    finally:
        _dispose_window(window, qt_application)


def test_scale_draft_repaints_the_program_frame(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="scale-draft.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_CORNER,)
    try:
        preview = _open(window, driver, project)
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        accepted = _samples(preview, points)
        assert accepted is not None
        driver.open_inspector_page("video")
        driver.press_slider(_SCALE_SLIDER)
        driver.move_slider(_SCALE_SLIDER, fraction=0.2)
        _wait_for_change(driver, preview, accepted, points=points)
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert session.observe().project.timeline.get_clip(
            _OVERLAY_CLIP
        ).compositing.transform.scale == Fraction(1)
        driver.escape_slider_drag(_SCALE_SLIDER)
        _wait_for_restore(driver, preview, accepted, points=points)
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )
    finally:
        _dispose_window(window, qt_application)


def test_crop_draft_repaints_only_its_own_region(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(
        tmp_path, name="crop-draft.movix.json", effects=(_crop_entry(),)
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_LEFT, _RIGHT)
    try:
        preview = _open(window, driver, project)
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        accepted = _samples(preview, points)
        assert accepted is not None
        driver.open_inspector_page("effects")
        panel = preview.root.effects_panel()
        panel.select_effect("effect-crop")
        driver.process_events()

        driver.press_slider(_CROP_LEFT_SLIDER)
        driver.move_slider(_CROP_LEFT_SLIDER, fraction=0.5)
        changed = _wait_for_change(driver, preview, accepted, points=points)
        # The drafted crop covers the left half only.
        assert changed[0] != accepted[0]
        assert changed[1] == accepted[1]
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert session.observe().project.timeline.get_clip(
            _OVERLAY_CLIP
        ).effects[0].params.left == Fraction(0)

        driver.escape_slider_drag(_CROP_LEFT_SLIDER)
        _wait_for_restore(driver, preview, accepted, points=points)
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )
    finally:
        _dispose_window(window, qt_application)


def _canvas_widget_point(
    preview: Any, display_x: float, display_y: float,
) -> tuple[float, float]:
    """Map one canvas display pixel to a widget position by hand.

    The Program canvas is fitted inside the preview label, so the test derives
    the widget position from the published canvas rectangle instead of asking
    the production geometry for its own expected value.
    """

    box = preview._composition_label().canvas_rect()
    scale = box.width() / 1_920.0
    return box.x() + display_x * scale, box.y() + display_y * scale


def test_canvas_crop_drag_repaints_then_commits_once(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(
        tmp_path, name="crop-canvas-drag.movix.json", effects=(_crop_entry(),)
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_LEFT, _RIGHT)
    try:
        preview = _open(window, driver, project)
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        accepted = _samples(preview, points)
        assert accepted is not None
        driver.open_inspector_page("effects")
        preview.root.effects_panel().select_effect("effect-crop")
        driver.wait_for(
            lambda: preview.crop_mode_active() and preview.crop_drag_enabled(),
            description="the selected Crop entry to enter canvas crop mode",
            timeout_ms=10_000,
        )

        # The left Crop handle sits on the source edge; dragging it to the
        # source center previews a half-width crop through the shared monitor
        # draft path, so the real Program pixels change left of the center.
        _start_x, handle_y = preview.crop_handle_point("left")
        center_x, _center_y = _canvas_widget_point(preview, 960.0, 540.0)
        preview.press_crop_handle("left")
        preview.move_crop_handle_to(center_x, handle_y)
        changed = _wait_for_change(driver, preview, accepted, points=points)
        assert changed[0] != accepted[0]
        assert changed[1] == accepted[1]
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert session.observe().project.timeline.get_clip(
            _OVERLAY_CLIP
        ).effects[0].params.left == Fraction(0)

        # Escape restores the accepted picture and writes nothing.
        preview.escape_crop_drag()
        _wait_for_restore(driver, preview, accepted, points=points)
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )

        # A real release is the single commit boundary for the same entry.
        preview.drag_crop_handle_to("left", center_x, handle_y)
        driver.wait_for(
            lambda: session.observe().project.timeline.get_clip(
                _OVERLAY_CLIP
            ).effects[0].params.left > Fraction(1, 3),
            description="the Crop release to commit the dragged inset once",
            observe=lambda: session.observe().project.timeline.get_clip(
                _OVERLAY_CLIP
            ).effects[0].params.left,
        )
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
    finally:
        _dispose_window(window, qt_application)


def test_mask_draft_repaints_while_set_mask_stays_the_commit(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(
        tmp_path,
        name="mask-draft.movix.json",
        effects=(_blur_with_mask_entry(),),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_LEFT, _RIGHT)
    try:
        preview = _open(window, driver, project)
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        accepted = _samples(preview, points)
        assert accepted is not None
        driver.open_inspector_page("effects")
        panel = preview.root.effects_panel()
        panel.select_effect("effect-blur")
        driver.process_events()
        accepted_mask = panel._mask_editors["center_x"].text()

        driver.press_slider(_MASK_CENTER_SLIDER)
        driver.move_slider(_MASK_CENTER_SLIDER, fraction=0.8)
        _wait_for_change(driver, preview, accepted, points=points)
        # A mask slider is still a composite draft: no command before Set Mask.
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert panel._mask_editors["center_x"].text() != accepted_mask
        assert session.observe().project.timeline.get_clip(
            _OVERLAY_CLIP
        ).effects[0].mask.center_x == Fraction(1, 4)

        driver.release_slider(_MASK_CENTER_SLIDER, fraction=0.8)
        driver.process_events()
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )

        preview.click_effect_control("movix-effect-mask-set")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count
            == before.editing.history.entry_count + 1,
            description="Set Mask to commit the composite draft once",
        )
        committed_mask = session.observe().project.timeline.get_clip(
            _OVERLAY_CLIP
        ).effects[0].mask
        assert committed_mask is not None
        assert committed_mask.center_x > Fraction(1, 4)
    finally:
        _dispose_window(window, qt_application)
