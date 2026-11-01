"""Capture the unified transition-block evidence on real media thumbnails.

The same script produces every image from the real ``WorkspaceWindow``: the
Timeline images are real ``grabWindow`` pixels of the Qt Quick leaf, and the
library image is a crop of the real composited window. Nothing is drawn or
post-processed.

The fixture is a real video+audio composite Clip pair, so the Timeline shows
decoded filmstrip frames instead of the placeholder tint, and it is opened at
the **default** editing density (no zoom) unless a step says otherwise.

Usage: ``python capture.py --out <directory>``.
"""

from __future__ import annotations

import argparse
import sys
import time
from math import ceil, floor
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from movix.core import (
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    TrackKind,
)
from movix.core._project_codec import project_to_bytes
from movix.media import CadenceProbeMode, import_probed_asset, probe_local_media
from tests.core.support import make_empty_project, project_document_context
from tests.ui.support import WorkspaceDriver
from tests.ui.support.composite import av_clip

WINDOW_SIZE = (1600, 900)
RATE = FrameRate(25)
CLIP_FRAMES = 100
TIMELINE_CROP = (0, 0, 1146, 200)
MEDIA = (
    Path(__file__).resolve().parents[3]
    / "tests"
    / "fixtures"
    / "media"
    / "av_sync_preview.mp4"
)


def _project(clip_frames: int = CLIP_FRAMES) -> object:
    project = make_empty_project(
        name="Transition block", project_id="transition-block", edit_rate=RATE,
    )
    probe = probe_local_media(
        MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    video = next(s for s in probe.streams if s.kind is StreamKind.VIDEO)
    audio = next(s for s in probe.streams if s.kind is StreamKind.AUDIO)
    video_stream = f"video-stream-{video.container_stream_index}"
    audio_stream = f"audio-stream-{audio.container_stream_index}"
    asset = import_probed_asset(
        project, probe, asset_id="camera", name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS, MEDIA.as_posix(),
        ),
        confirmed_stream_ids=(video_stream, audio_stream),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    for index in range(2):
        editor.insert_clip("track", av_clip(
            f"clip-{index}", asset.id, video_stream, audio_stream,
            duration=Time.frames(clip_frames, RATE),
            timeline_start=Time.frames(index * clip_frames, RATE),
            source_start=Time.frames(index * clip_frames, RATE),
        ))
    return project


def _write(path: Path, project: object) -> Path:
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path


def _wait_for(application: QApplication, predicate, *, timeout: float = 40.0):
    deadline = time.monotonic() + timeout
    while True:
        application.processEvents()
        if predicate():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def _settle(application: QApplication, rounds: int = 40) -> None:
    for _ in range(rounds):
        application.processEvents()
        time.sleep(0.005)


def _open(application: QApplication, path: Path, *, scale_1x: bool):
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    theme_owner = _QtSemanticThemeOwner(application=application)
    translation = _QtTranslationOwner(
        application=application, _locale_name="zh_CN",
    )
    window = WorkspaceWindow()
    window._install_semantic_theme_owner(theme_owner)
    window._translation_owner = translation
    assert window.open_project(path)
    window.resize(*WINDOW_SIZE)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    timeline = driver.timeline()
    if scale_1x:
        # Reach a readable density through the real Zoom In tool.
        timeline.zoom_in_until_scale_at_least(1.0)
    driver.wait_for(
        lambda: timeline.root._input_envelope() is not None,
        description="first accepted Timeline envelope",
        timeout_ms=30_000,
    )
    # The images must show real decoded frames, not the placeholder tint.
    ready = _wait_for(
        application,
        lambda: _filmstrip_ready(timeline),
    )
    print(f"filmstrip ready: {ready}")
    _settle(application, 60)
    return window, driver, timeline


def _filmstrip_ready(timeline: object) -> bool:
    envelope = timeline.root._input_envelope()
    if envelope is None:
        return False
    return any(
        sample.state == "ready"
        for visual in envelope.snapshot.filmstrip_visuals
        for sample in visual.samples
    )


def _cues(timeline: object) -> list:
    envelope = timeline.root._input_envelope()
    if envelope is None:
        return []
    return [
        cue for cue in envelope.snapshot.caption_cues
        if cue.kind == "transition"
    ]


def _cue(timeline: object, label: str):
    return next(cue for cue in _cues(timeline) if cue.label == label)


def _geometry(timeline: object, cue: object) -> tuple[float, ...]:
    envelope = timeline.root._input_envelope()
    left, top, width, height = timeline.root._caption_cue_window_geometry(
        cue, envelope,
    )
    return float(left), float(top), float(width), float(height)


def _painted(timeline: object, cue: object) -> dict:
    """The rectangle and grips the real leaf paints, in window coordinates."""

    return timeline.caption_cue_rendered_window_rect(cue.visual_key)


def _body_point(timeline: object, cue: object) -> QPoint:
    """The visible centre of the painted block."""

    rect = _painted(timeline, cue)
    return QPoint(
        int(round(float(rect["x"]) + float(rect["width"]) / 2)),
        int(round(float(rect["y"]) + float(rect["height"]) / 2)),
    )


def _edge_point(timeline: object, cue: object, *, edge: str) -> QPoint:
    """The visible border/grip, never the widened hit lane outside the block."""

    rect = _painted(timeline, cue)
    left = float(rect["x"])
    width = float(rect["width"])
    x = ceil(left) if edge == "start" else floor(left + width)
    y = float(rect["y"]) + float(rect["height"]) / 2
    return QPoint(int(x), int(round(y)))


def _drop(
    application: QApplication, driver: WorkspaceDriver, timeline: object,
    tool: str, clip_id: str, *, edge: str,
) -> None:
    before = len(_cues(timeline))
    driver.drag_library_card_to_clip(
        "transitions", tool, timeline, clip_id, edge=edge,
    )
    placed = _wait_for(
        application,
        lambda: len(_cues(timeline)) > before,
        timeout=60.0,
    )
    assert placed, f"{tool} block did not appear"
    _settle(application, 60)


def _save_timeline(timeline: object, directory: Path, name: str) -> None:
    image = timeline.quick_view.grabWindow()
    left, top, width, height = TIMELINE_CROP
    image = image.copy(left, top, width, min(image.height() - top, height))
    target = directory / f"{name}.png"
    image.save(str(target))
    print(f"saved {target} ({image.width()}x{image.height()})")


def _save_window_region(
    window: QWidget, widget: QWidget, directory: Path, name: str,
) -> None:
    origin = widget.mapTo(window, QPoint(0, 0))
    image = window.grab().copy(
        origin.x(), origin.y(), widget.width(), widget.height(),
    )
    target = directory / f"{name}.png"
    image.save(str(target))
    print(f"saved {target} ({image.width()}x{image.height()})")


def _hold_drag(
    application: QApplication, timeline: object, point: QPoint, dx: int,
    *, before_release,
) -> None:
    QTest.mousePress(
        timeline.quick_view, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier, point,
    )
    _settle(application, 10)
    for index in range(1, 5):
        QTest.mouseMove(
            timeline.quick_view,
            QPoint(point.x() + round(dx * index / 4), point.y()),
        )
        _settle(application, 8)
    before_release()
    QTest.keyClick(timeline.quick_view, Qt.Key.Key_Escape)
    _settle(application, 10)
    QTest.mouseRelease(
        timeline.quick_view, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier, QPoint(point.x() + dx, point.y()),
    )
    _settle(application, 40)


def _widget(workspace: WorkspaceDriver, name: str) -> QWidget:
    page = workspace._tabs.currentWidget()
    found = page.findChild(QWidget, name)
    if found is None:
        raise AssertionError(f"missing widget {name!r}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    arguments = parser.parse_args(argv)
    directory = Path(arguments.out)
    directory.mkdir(parents=True, exist_ok=True)
    work = directory / "_projects"
    work.mkdir(exist_ok=True)

    application = QApplication.instance() or QApplication(sys.argv[:1])

    # --- default density: all three kinds on one composite Clip pair
    window = None
    try:
        path = _write(work / "default.movix", _project())
        window, driver, timeline = _open(application, path, scale_1x=False)
        _drop(application, driver, timeline, "cross_dissolve", "clip-0",
              edge="end")
        _drop(application, driver, timeline, "fade_from_color", "clip-1",
              edge="start")
        _drop(application, driver, timeline, "fade_to_color", "clip-0",
              edge="end")
        _save_timeline(timeline, directory, "block-default-density")

        cue = _cue(timeline, "cross_dissolve")
        QTest.mouseClick(
            timeline.quick_view, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, _body_point(timeline, cue),
        )
        _settle(application, 40)
        _save_timeline(timeline, directory, "block-selected-default-density")

        library = window._current_runtime().workspace_layout.library
        driver.open_library_section("transitions")
        _settle(application, 20)
        timeline.toggle_track_lock(0)
        try:
            driver.drag_library_card_to_clip(
                "transitions", "cross_dissolve", timeline, "clip-0",
                edge="end",
            )
        finally:
            timeline.toggle_track_lock(0)
        _settle(application, 40)
        _save_window_region(
            window, _widget(driver, "movix-feature-library"), directory,
            "refused-drop-reason",
        )
        print(f"refusal hint: {library.hint.text()}")
    finally:
        if window is not None:
            window.hide()
            window.deleteLater()
            _settle(application)

    # --- 1x density: the same family at a readable width, with live drags
    window = None
    try:
        path = _write(work / "zoon1x.movix", _project())
        window, driver, timeline = _open(application, path, scale_1x=True)
        _drop(application, driver, timeline, "cross_dissolve", "clip-0",
              edge="end")
        _save_timeline(timeline, directory, "block-1x")

        cue = _cue(timeline, "cross_dissolve")
        QTest.mouseClick(
            timeline.quick_view, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, _body_point(timeline, cue),
        )
        _settle(application, 40)
        _save_timeline(timeline, directory, "block-1x-selected")

        cue = _cue(timeline, "cross_dissolve")
        dx = round(float(
            timeline.window_pixels_for_seconds(Time.frames(45, RATE))
        ))
        _hold_drag(
            application, timeline, _body_point(timeline, cue), dx,
            before_release=lambda: _save_timeline(
                timeline, directory, "block-1x-body-drag",
            ),
        )
        cue = _cue(timeline, "cross_dissolve")
        _hold_drag(
            application, timeline,
            _edge_point(timeline, cue, edge="end"), dx,
            before_release=lambda: _save_timeline(
                timeline, directory, "block-1x-edge-drag",
            ),
        )
    finally:
        if window is not None:
            window.hide()
            window.deleteLater()
            _settle(application)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
