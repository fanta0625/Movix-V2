"""Real Workspace proof of the placement frame-size default and explicit fit.

Owner: ``movix.ui.qt``. These tests drive the formal ``WorkspaceWindow`` through
the semantic ``WorkspaceDriver``: a real Media Panel drag, the real Inspector
frame-size entries and the real Transform projection. They observe only what a
user can see (the persisted composition, the Inspector value and the canvas
composition frame), never a private handler.

The media is the real 160x96 ``preview_25fps.mp4`` fixture imported through the
production probe/import path, so the source display facts are admitted exactly
the way the product admits them.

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
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.app import ClipFitMode  # noqa: E402
from movix.core import (  # noqa: E402
    Clip,
    ClipCompositing,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    CropEffectParams,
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
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    probe_local_media,
)
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.composite import video_element  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA_NAME = "preview_25fps.mp4"
_ASSET_ID = "asset-frame-size"
_STREAM_ID = "video-frame-size"
_CLIP_ID = "clip-frame-size"
# 160x96 source in a 1920x1080 canvas: 1920/160 = 12, 1080/96 = 45/4.
_FIT_SCALE = Fraction(45, 4)
_FILL_SCALE = Fraction(12)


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
    canvas: ProgramCanvas = ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    transform: ClipTransform | None = None,
    effects: tuple = (),
    with_clip: bool = True,
    name: str = "frame-size.movix.json",
) -> Path:
    """One imported fixture Asset and (optionally) one Media Clip."""

    media = directory / _MEDIA_NAME
    shutil.copy2(_FIXTURES / _MEDIA_NAME, media)
    stat = media.stat()
    probe = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    project = Project.create(
        name="Frame size",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(FrameRate(25, 1), canvas),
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
    if with_clip:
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
    target = directory / name
    project.save_json(target)
    return target


def _session(window: WorkspaceWindow):
    tab = next(item for item in window.workspace.observe().tabs if item.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def _open(
    window: WorkspaceWindow,
    driver: WorkspaceDriver,
    path: Path,
):
    window.resize(1_920, 1_080)
    assert window.open_project(path) is not None
    window.show()
    driver.process_events()
    return _session(window)


def _only_clip(session_module: Any):
    clips = session_module.observe().project.timeline.clips
    assert len(clips) == 1
    return clips[0]


def _select(driver: WorkspaceDriver, clip_id: str):
    timeline = driver.timeline()
    preview = driver.preview()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
    )
    timeline.select_clip(clip_id)
    driver.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame for the selected Clip",
    )
    return timeline, preview


def _activate_source(window: WorkspaceWindow, driver: WorkspaceDriver):
    """Load the Asset into the Source Monitor like a Media Panel double click."""

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    runtime = window._current_runtime()
    source_runtime = None if runtime is None else runtime.source_runtime
    driver.wait_for(
        lambda: source_runtime is not None
        and not source_runtime._current_observation_checking,
        description="activated source media observation to settle",
        timeout_ms=10_000,
    )
    return driver.source_monitor()


def _canvas_ratios(preview: Any) -> tuple[float, float]:
    """Return the composition frame size relative to the fitted canvas rect."""

    frame = preview.composition_frame_points()
    assert len(frame) == 4
    rect = preview.canvas_rect()
    xs = [point[0] for point in frame]
    ys = [point[1] for point in frame]
    return (
        (max(xs) - min(xs)) / float(rect.width()),
        (max(ys) - min(ys)) / float(rect.height()),
    )


def _close(window: WorkspaceWindow, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def test_media_panel_drop_fits_the_new_clip_and_is_one_undo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """"Set to Frame Size" happens inside the drop transaction."""

    project_file = _project(
        tmp_path, with_clip=False, name="empty-timeline.movix.json"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        timeline = driver.timeline()
        before = session.observe()
        target = timeline.canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_to_timeline(_ASSET_ID, target)
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="dropped media to commit one composite card",
        )
        after = session.observe()
        clip = _only_clip(session)
        assert isinstance(clip.compositing, ClipCompositing)
        assert clip.compositing.transform == ClipTransform(scale=_FIT_SCALE)
        # The whole placement is one history entry: the Track, the Clip and its
        # frame-size default arrive together, so one Undo removes everything.
        assert after.editing.version.project_revision == (
            before.editing.version.project_revision + 1
        )

        _timeline, preview = _select(driver, clip.id)
        driver.wait_for(
            lambda: preview.compositing_scale_text() == "45/4",
            description="Inspector projecting the fitted scale",
        )
        width_ratio, height_ratio = _canvas_ratios(preview)
        # 160 x 11.25 = 1800 of the 1920 canvas width; 96 x 11.25 = 1080 of its
        # 1080 height, so the picture is pillarboxed and vertically exact.
        assert width_ratio == pytest.approx(1_800 / 1_920, abs=0.01)
        assert height_ratio == pytest.approx(1.0, abs=0.01)

        timeline.click_undo()
        driver.wait_for(
            lambda: session.observe().project.timeline.clips == (),
            description="one Undo removing the placement and its fit",
        )
        timeline.click_redo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="Redo restoring the placement",
        )
        restored = _only_clip(session)
        assert restored.compositing.transform == ClipTransform(
            scale=_FIT_SCALE
        )
    finally:
        _close(window, qt_application)


def test_media_drop_on_an_existing_lane_gets_the_same_composition(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The lane target changes the time, never the composition."""

    project_file = _project(
        tmp_path, with_clip=False, name="existing-lane.movix.json"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        timeline = driver.timeline()
        target = timeline.lane_global_point(0, Time.zero())
        driver.drag_media_asset_to_timeline(_ASSET_ID, target)
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="dropped media to commit one composite card",
        )
        clip = _only_clip(session)
        assert clip.compositing.transform == ClipTransform(scale=_FIT_SCALE)
    finally:
        _close(window, qt_application)


def test_media_card_quick_add_gets_the_same_composition(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The Media card Add entry reuses the Source Append placement plan."""

    project_file = _project(
        tmp_path, with_clip=False, name="card-add.movix.json"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        media = driver.media_panel()
        media.select_asset(_ASSET_ID)
        driver.wait_for(
            media.add_to_timeline_enabled,
            description="Media card Add entry to become available",
        )
        media.click_add_to_timeline()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.clips) == 1,
            description="card Add to place the media once",
        )
        clip = _only_clip(session)
        assert clip.compositing.transform == ClipTransform(scale=_FIT_SCALE)
    finally:
        _close(window, qt_application)


def test_existing_project_keeps_its_composition_on_open(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Opening a document never re-measures an existing Clip."""

    project_file = _project(tmp_path, name="existing.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        clip = _only_clip(session)
        _timeline, preview = _select(driver, clip.id)
        driver.wait_for(
            lambda: preview.compositing_scale_text() == "1",
            description="Inspector keeping the document's scale",
        )
        assert clip.compositing.transform == ClipTransform()
        width_ratio, height_ratio = _canvas_ratios(preview)
        # The un-fitted 160x96 picture is drawn at its original size.
        assert width_ratio == pytest.approx(160 / 1_920, abs=0.01)
        assert height_ratio == pytest.approx(96 / 1_080, abs=0.01)
    finally:
        _close(window, qt_application)


def test_inspector_fit_and_fill_commit_one_transaction_each(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The two explicit frame-size entries write the exact absolute value."""

    project_file = _project(tmp_path, name="editor.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        clip = _only_clip(session)
        timeline, preview = _select(driver, clip.id)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FIT),
            description="frame-size entries to become available",
        )
        baseline_revision = session.observe().editing.version.project_revision

        preview.click_frame_size(ClipFitMode.FILL)
        driver.wait_for(
            lambda: _only_clip(session).compositing.transform
            == ClipTransform(scale=_FILL_SCALE),
            description="Fill writing the covering scale",
        )
        driver.wait_for(
            lambda: preview.compositing_scale_text() == "12",
            description="Inspector projecting the filled scale",
        )
        assert session.observe().editing.version.project_revision == (
            baseline_revision + 1
        )
        width_ratio, height_ratio = _canvas_ratios(preview)
        # Fill covers the canvas: 160 x 12 = 1920 exactly, and 96 x 12 = 1152
        # overflows the 1080 height (the overflow is what gets cropped).
        assert width_ratio == pytest.approx(1.0, abs=0.01)
        assert height_ratio == pytest.approx(1_152 / 1_080, abs=0.01)

        timeline.click_undo()
        driver.wait_for(
            lambda: _only_clip(session).compositing.transform
            == ClipTransform(),
            description="one Undo restoring the previous composition",
        )

        before_fit = session.observe().editing.version.project_revision
        preview.click_frame_size(ClipFitMode.FIT)
        driver.wait_for(
            lambda: _only_clip(session).compositing.transform
            == ClipTransform(scale=_FIT_SCALE),
            description="Fit writing the fitting scale",
        )
        driver.wait_for(
            lambda: preview.compositing_scale_text() == "45/4",
            description="Inspector projecting the fitted scale",
        )
        # One entry per explicit operation, independent of the Undo before it.
        assert session.observe().editing.version.project_revision == (
            before_fit + 1
        )
        # Neither entry touched the effect stack or the Clip's time domain.
        placed = _only_clip(session)
        assert placed.effects == ()
        assert placed.timeline_range == TimeRange(Time.zero(), Time.seconds(2))
    finally:
        _close(window, qt_application)


def test_canvas_change_does_not_overwrite_the_composition(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Changing the project canvas never re-fits existing Clips."""

    project_file = _project(
        tmp_path,
        transform=ClipTransform(scale=_FIT_SCALE),
        name="canvas-change.movix.json",
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        clip_id = _only_clip(session).id
        driver.set_program_canvas(width=1_280, height=720)
        driver.wait_for(
            lambda: session.observe().project.sequence.program_settings.canvas.width_pixels
            == 1_280,
            description="Program canvas change to commit",
        )
        assert session.observe().project.timeline.get_clip(
            clip_id
        ).compositing.transform == ClipTransform(scale=_FIT_SCALE)
    finally:
        _close(window, qt_application)


def test_copy_paste_and_duplicate_keep_the_edited_composition(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Copies carry the authored Transform verbatim; nothing re-measures them."""

    edited = ClipTransform(
        position_x=Fraction(120),
        position_y=Fraction(-40),
        scale=Fraction(3),
    )
    project_file = _project(
        tmp_path, transform=edited, name="copy-paste.movix.json"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        timeline = driver.timeline()
        source = _only_clip(session)
        assert source.compositing.transform == edited
        driver.wait_for(
            lambda: timeline.visible_track_count() >= 1,
            description="rendered tracks to appear",
        )

        # Paste needs the tab's explicit target Media track, so the user loads
        # the Asset into the Source Monitor and targets V1 first.
        source_monitor = _activate_source(window, driver)
        source_monitor.toggle_track_target("v1")
        driver.wait_for(
            lambda: source_monitor.track_target_active("v1"),
            description="V1 to become the paste target track",
        )
        timeline.focus_timeline()
        driver.wait_for(
            lambda: "Focus the Timeline first."
            not in timeline.edit_action_status_tip("paste"),
            description="the Timeline to own command focus again",
        )

        timeline.select_clip(source.id)
        timeline.copy_clips_from_product_menu()
        driver.preview().seek_to_time(Time.seconds(2))
        driver.wait_for(
            lambda: timeline.playhead() >= Time.seconds(2),
            description="playhead to move past the source Clip",
        )
        timeline.select_clip(source.id)
        timeline.paste_clips_from_product_menu()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.clips) == 2,
            description="paste to place a copied Clip",
        )
        pasted = [
            item
            for item in session.observe().project.timeline.clips
            if item.id != source.id
        ][0]
        assert pasted.compositing.transform == edited

        # Duplicate follows its own source Clip; the pasted copy occupies the
        # next slot, so the user duplicates the copy to keep both.
        timeline.select_clip(pasted.id)
        timeline.duplicate_clips_from_product_menu()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.clips) == 3,
            description="Duplicate to place a third Clip",
        )
        for item in session.observe().project.timeline.clips:
            assert item.compositing.transform == edited
    finally:
        _close(window, qt_application)


def test_fit_value_survives_save_and_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _project(tmp_path, name="save-reopen.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        clip = _only_clip(session)
        _timeline, preview = _select(driver, clip.id)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FIT),
            description="frame-size entries to become available",
        )
        preview.click_frame_size(ClipFitMode.FIT)
        driver.wait_for(
            lambda: preview.compositing_scale_text() == "45/4",
            description="Inspector projecting the fitted scale",
        )
        driver.save_current_project()
        driver.wait_for(
            lambda: not window.workspace.observe().tabs[0].is_dirty,
            description="the project to become clean after Save",
        )
        context = ProjectDocumentContext(
            _flavor(), str(project_file.resolve()).replace("\\", "/")
        )
        reopened = project_from_bytes(
            project_file.read_bytes(), source_context=context
        )
        assert reopened.timeline.clips[0].compositing.transform == (
            ClipTransform(scale=_FIT_SCALE)
        )
    finally:
        _close(window, qt_application)


def test_rotated_fill_preserves_rotation_and_crop_and_undoes_once(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The explicit Fill keeps every authored field and is one Undo."""

    crop = ClipEffect(
        "crop-rotated",
        ClipEffectKind.CROP,
        params=CropEffectParams(right=Fraction(1, 2)),
    )
    authored = ClipTransform(rotation_degrees_cw=Fraction(45))
    project_file = _project(
        tmp_path,
        transform=authored,
        effects=(crop,),
        name="rotated-fill.movix.json",
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        clip = _only_clip(session)
        timeline, preview = _select(driver, clip.id)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FILL),
            description="frame-size entries to become available",
        )
        before = session.observe()
        entries_before = before.editing.history.entry_count

        preview.click_frame_size(ClipFitMode.FILL)
        driver.wait_for(
            lambda: _only_clip(session).compositing.transform.scale
            != Fraction(1),
            description="Fill writing the rotated covering scale",
        )
        after = session.observe()
        filled = _only_clip(session)
        assert after.editing.history.entry_count == entries_before + 1
        # Rotation and the Crop entry survive the operation unchanged.
        assert filled.compositing.transform.rotation_degrees_cw == Fraction(45)
        assert filled.compositing.transform.mirror_horizontal is False
        assert filled.effects == (crop,)
        assert filled.compositing.opacity == Fraction(1)
        # Only scale/position moved.
        assert filled.compositing.transform.scale > Fraction(1)
        # The 45 degree cover needs far more than the axis-aligned 0.905 the
        # rejected bound-based basis would have written.
        assert float(filled.compositing.transform.scale) > 1.9
        driver.wait_for(
            lambda: preview.compositing_scale_text()
            == _fraction_text(filled.compositing.transform.scale),
            description="Inspector projecting the filled scale",
        )

        timeline.click_undo()
        driver.wait_for(
            lambda: _only_clip(session).compositing.transform == authored,
            description="one Undo restoring the authored composition",
        )
        restored = _only_clip(session)
        assert restored.compositing.transform.rotation_degrees_cw == Fraction(45)
        assert restored.effects == (crop,)
        # One Undo consumed the single Fill entry and offered exactly one Redo.
        undone = session.observe().editing.history
        assert undone.cursor == entries_before
        assert undone.can_undo is False
        assert undone.can_redo is True
    finally:
        _close(window, qt_application)


def test_rotated_fill_above_the_scale_limit_is_refused_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A clip already at the maximum scale cannot be filled after rotation."""

    # A sliver Crop leaves a visible picture far too small to cover the canvas
    # at 45 degrees with a scale inside the Core range.
    sliver = ClipEffect(
        "crop-sliver",
        ClipEffectKind.CROP,
        params=CropEffectParams(right=Fraction(19, 20)),
    )
    authored = ClipTransform(rotation_degrees_cw=Fraction(45))
    project_file = _project(
        tmp_path,
        transform=authored,
        effects=(sliver,),
        name="rotated-limit.movix.json",
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        session = _open(window, driver, project_file)
        clip = _only_clip(session)
        timeline, preview = _select(driver, clip.id)
        driver.wait_for(
            lambda: preview.frame_size_enabled(ClipFitMode.FILL),
            description="frame-size entries to become available",
        )
        before = session.observe()
        preview.click_frame_size(ClipFitMode.FILL)
        driver.wait_for(
            lambda: bool(window.statusBar().currentMessage()),
            description="explicit refusal feedback",
        )
        after = session.observe()
        # Whole-group refusal: no history entry, no revision, no value change.
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert after.editing.version.project_revision == (
            before.editing.version.project_revision
        )
        assert _only_clip(session).compositing.transform == authored
        assert _only_clip(session).effects == (sliver,)
        assert timeline.rendered_card_count() >= 1
    finally:
        _close(window, qt_application)


def _fraction_text(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"
