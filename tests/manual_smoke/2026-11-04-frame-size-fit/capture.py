"""Capture the real Workspace for the frame-size fit evidence.

Owner: ``tests/manual_smoke``. The script opens the formal ``WorkspaceWindow``,
drops the real 160x96 fixture through the real Media Panel drag, and grabs the
window with ``QWidget.grab()``. It runs unchanged against the current working
tree and against a ``git archive HEAD`` snapshot (the Inspector frame-size
entries only exist in the current tree, so they are optional here).

Usage:
    python capture.py --out tests/.tmp/frame-size-after
"""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "tests" / "fixtures" / "media"
MEDIA_NAME = "preview_25fps.mp4"
SAMPLE_TIME = None  # set in main() from the edit rate
ASSET_ID = "asset-frame-size"
STREAM_ID = "video-frame-size"


def _flavor():
    from movix.core import MediaPathFlavor

    return (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )


def _file_identity(stat_result):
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


def _project(directory: Path) -> Path:
    from movix.core import (
        ColorInterpretationOrigin,
        ColorMatrix,
        ColorMetadataField,
        ColorPrimaries,
        ColorRange,
        ColorTransfer,
        FrameRate,
        LocalSemanticMediaTarget,
        ProgramCanvas,
        ProgramSettings,
        Project,
        VideoColorInterpretation,
    )
    from movix.media import (
        CadenceProbeMode,
        adapt_probe_to_expected_media_baseline,
        import_probed_asset,
        probe_local_media,
    )

    directory.mkdir(parents=True, exist_ok=True)
    media = directory / MEDIA_NAME
    shutil.copy2(FIXTURES / MEDIA_NAME, media)
    stat = media.stat()
    probe = probe_local_media(
        media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Frame size evidence",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, __import__("fractions").Fraction(1, 1)),
        ),
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=ASSET_ID,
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
        stream_ids={0: STREAM_ID},
        confirmed_stream_ids=(STREAM_ID,),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id=ASSET_ID,
            stream_id=asset.get_stream(STREAM_ID).id,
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
    target = directory / "frame-size-evidence.movix.json"
    project.save_json(target)
    return target


def _open(window, application, path: Path):
    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner
    from tests.ui.support.semantic import WorkspaceDriver

    theme_owner = _QtSemanticThemeOwner(application=application)
    translation = _QtTranslationOwner(
        application=application, _locale_name="zh_CN",
    )
    window._install_semantic_theme_owner(theme_owner)
    window._translation_owner = translation
    window.resize(1_920, 1_080)
    assert window.open_project(path) is not None
    window.show()
    application.processEvents()
    return WorkspaceDriver(window, application=application)


def _session(window):
    tab = next(item for item in window.workspace.observe().tabs if item.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def _grab(window, timeline, target: Path) -> None:
    """Grab the window and patch in the real Timeline leaf pixels.

    ``QWidget.grab()`` does not composite the Qt Quick native child window, so
    the Timeline region would be empty. The leaf's own ``grabWindow()`` pixels
    are pasted at its real window position: both halves are real captures of
    the same window, nothing is drawn by hand.
    """

    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QPainter
    from PySide6.QtWidgets import QWidget

    target.parent.mkdir(parents=True, exist_ok=True)
    image = window.grab()
    quick = timeline.quick_view
    container = window.findChild(QWidget, "movix-timeline-quick-container")
    if container is None:
        raise AssertionError("Timeline has no embedded Quick container")
    origin = container.mapTo(window, QPoint(0, 0))
    painter = QPainter(image)
    painter.drawImage(origin, quick.grabWindow())
    painter.end()
    image.save(str(target))
    print(f"wrote {target}")


def _scale_text(preview) -> str:
    return preview.compositing_field_text("movix-preview-transform-scale")


def _frame_size_button(root, mode: str):
    from PySide6.QtWidgets import QPushButton

    return root.findChild(QPushButton, f"movix-preview-frame-size-{mode}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    work = out.parent / f"{out.name}-project"

    from PySide6.QtWidgets import QApplication

    from movix.core import Time
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support.semantic import close_workspace_preview_runtimes

    global SAMPLE_TIME

    application = QApplication.instance() or QApplication([])
    project_file = _project(work)
    SAMPLE_TIME = Time.frames(12, __import__("movix.core", fromlist=["FrameRate"]).FrameRate(25))

    window = WorkspaceWindow()
    try:
        driver = _open(window, application, project_file)
        timeline = driver.timeline()
        preview = driver.preview()
        target = timeline.canvas_global_point(Time.seconds(1))
        driver.drag_media_asset_to_timeline(ASSET_ID, target)
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="dropped media card",
            timeout_ms=30_000,
        )
        clip = _session(window).observe().project.timeline.clips[0]
        timeline.select_clip(clip.id)
        driver.wait_for(
            lambda: preview.has_preview_image(),
            description="accepted Program frame",
            timeout_ms=30_000,
        )
        preview.seek_to_time(SAMPLE_TIME)
        driver.wait_for(
            lambda: time_reached(preview, SAMPLE_TIME),
            description="Program frame inside the dropped clip",
            timeout_ms=30_000,
        )
        driver.wait_for(
            lambda: timeline.rendered_card_count() >= 1,
            description="rendered card for the dropped clip",
            timeout_ms=30_000,
        )
        for _ in range(40):
            application.processEvents()
        _grab(window, timeline, out / "placed.png")
        print("scale after placement:", _scale_text(preview))

        for mode in ("fill", "fit"):
            button = _frame_size_button(window, mode)
            if button is None:
                print(f"no {mode} entry in this tree")
                continue
            button.click()
            driver.process_events()
            driver.wait_for(
                lambda: time_reached(preview, SAMPLE_TIME),
                description="refreshed Program frame",
                timeout_ms=30_000,
            )
            _grab(window, timeline, out / f"{mode}.png")
            print(f"scale after {mode}:", _scale_text(preview))

        # Rotated Fill: the picture itself must cover the canvas, so the four
        # canvas corners must show picture pixels, not program black. The
        # rotation is authored through the real Inspector field.
        if _frame_size_button(window, "fill") is not None:
            field = preview.compositing_field("movix-preview-transform-rotation")
            field.setFocus()
            field.selectAll()
            from PySide6.QtTest import QTest

            QTest.keyClicks(field, "45")
            QTest.keyClick(field, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.Key.Key_Return)
            driver.process_events()
            driver.wait_for(
                lambda: _scale_text(preview) != "",
                description="rotation commit to settle",
                timeout_ms=30_000,
            )
            button = _frame_size_button(window, "fill")
            button.click()
            driver.process_events()
            _settle(application, 60)
            preview.seek_to_time(SAMPLE_TIME)
            driver.wait_for(
                lambda: _corners_not_black(preview),
                description="rotated fill covering every canvas corner",
                timeout_ms=30_000,
            )
            _grab(window, timeline, out / "rotated-fill.png")
            print(
                "scale after rotated fill:",
                _scale_text(preview),
                "rotation:",
                preview.compositing_field_text(
                    "movix-preview-transform-rotation"
                ),
                "corner samples:",
                _corner_samples(preview),
            )
    finally:
        close_workspace_preview_runtimes(window)
        window.hide()
        window.deleteLater()
        application.processEvents()


def _settle(application, rounds: int) -> None:
    import time

    for _ in range(rounds):
        application.processEvents()
        time.sleep(0.005)


def _corner_samples(preview):
    from PySide6.QtGui import QImage

    frame = preview.root.qt_av_frame
    if frame is None or getattr(frame, "image", None) is None:
        return None
    image = frame.image
    if image.format() != QImage.Format.Format_RGB888:
        image = image.convertToFormat(QImage.Format.Format_RGB888)
    raw = image.constBits().tobytes()
    width, height = 1_920, 1_080
    inset = 24
    points = (
        (inset, inset),
        (width - 1 - inset, inset),
        (width - 1 - inset, height - 1 - inset),
        (inset, height - 1 - inset),
        (width // 2, height // 2),
    )
    samples = []
    for x, y in points:
        offset = (y * width + x) * 3
        samples.append((raw[offset], raw[offset + 1], raw[offset + 2]))
    return tuple(samples)


def _corners_not_black(preview) -> bool:
    samples = _corner_samples(preview)
    return samples is not None and not any(
        sum(pixel) <= 12 for pixel in samples
    )


def time_reached(preview, at) -> bool:
    frame = preview.root.qt_av_frame
    return frame is not None and frame.request.timeline_time == at


if __name__ == "__main__":
    main()
