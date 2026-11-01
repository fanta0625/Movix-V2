"""Capture the reference-editor alignment evidence (library, seam, inspector).

The same script runs against two source trees so the "before" and "after"
series are produced by identical window, zoom and fixture conditions:

* before: a pristine ``git archive HEAD`` snapshot (the pre-change code),
* after:  the working tree.

Every image is a real ``grab`` of a real Workspace widget or of the real Qt
Quick Timeline leaf. Nothing is drawn or post-processed.

Usage: ``python capture.py --out <directory>``.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGroupBox, QWidget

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
from tests.ui.support.composite import video_clip

WINDOW_SIZE = (1600, 900)
ZOOM_SCALE = 2
TIMELINE_CROP = (0, 0, 1146, 170)
RATE = FrameRate(25)
CLIP_FRAMES = 50
MEDIA = (
    Path(__file__).resolve().parents[3] / "tests/fixtures/media/av_sync_preview.mp4"
)


def _write_project(path: Path, project: object) -> Path:
    path.write_bytes(
        project_to_bytes(
            project, target_context=project_document_context(path),
        )
    )
    return path


def _cut_project() -> object:
    project = make_empty_project(
        name="Evidence cut", project_id="evidence-cut", edit_rate=RATE,
    )
    probe = probe_local_media(
        MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    video = next(s for s in probe.streams if s.kind is StreamKind.VIDEO)
    stream_id = f"video-stream-{video.container_stream_index}"
    asset = import_probed_asset(
        project, probe, asset_id="camera", name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS, MEDIA.as_posix(),
        ),
        confirmed_stream_ids=(stream_id,),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    for index, source_start in enumerate((0, 50)):
        editor.insert_clip("track", video_clip(
            f"clip-{index}", asset.id, stream_id,
            duration=Time.frames(CLIP_FRAMES, RATE),
            timeline_start=Time.frames(index * CLIP_FRAMES, RATE),
            source_start=Time.frames(source_start, RATE),
        ))
    return project


def _open(application: QApplication, path: Path):
    """Open the tab with the real theme and the real zh_CN catalogue."""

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
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    timeline.zoom_in_until_scale_at_least(ZOOM_SCALE)
    _wait_for(application, lambda: _filmstrip_ready(timeline))
    for _ in range(40):
        application.processEvents()
    return window, workspace, timeline


def _filmstrip_ready(timeline: object) -> bool:
    envelope = timeline.root._input_envelope()
    if envelope is None:
        return False
    return any(
        sample.state == "ready"
        for visual in envelope.snapshot.filmstrip_visuals
        for sample in visual.samples
    )


def _wait_for(application: QApplication, predicate, *, timeout: float = 30.0):
    deadline = time.monotonic() + timeout
    while True:
        application.processEvents()
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.02)


def _settle(application: QApplication, rounds: int = 40) -> None:
    for _ in range(rounds):
        application.processEvents()


def _save_widget(
    window: QWidget, widget: QWidget, directory: Path, name: str,
) -> None:
    """Crop one region out of the real composited window pixels.

    A child ``grab`` can render without the application theme layers, so the
    region is taken from the window image the user actually sees.
    """

    from PySide6.QtCore import QPoint

    origin = widget.mapTo(window, QPoint(0, 0))
    image = window.grab().copy(
        origin.x(), origin.y(), widget.width(), widget.height(),
    )
    target = directory / f"{name}.png"
    image.save(str(target))
    print(f"saved {target} ({image.width()}x{image.height()})")


def _save_timeline(timeline: object, directory: Path, name: str) -> None:
    image = timeline.quick_view.grabWindow()
    left, top, width, height = TIMELINE_CROP
    image = image.copy(left, top, width, min(image.height() - top, height))
    target = directory / f"{name}.png"
    image.save(str(target))
    print(f"saved {target} ({image.width()}x{image.height()})")


def _widget(workspace: WorkspaceDriver, name: str) -> QWidget:
    page = workspace._tabs.currentWidget()
    found = page.findChild(QWidget, name)
    if found is None:
        raise AssertionError(f"missing widget {name!r}")
    return found


def _cues(timeline: object, kind: str) -> list:
    envelope = timeline.root._input_envelope()
    if envelope is None:
        return []
    return [
        cue for cue in envelope.snapshot.caption_cues if cue.kind == kind
    ]


def _capture_library(
    application: QApplication,
    workspace: WorkspaceDriver,
    window: QWidget,
    directory: Path,
) -> None:
    workspace.open_library_section("effects")
    _settle(application)
    _save_widget(window, _widget(workspace, "movix-feature-library"), directory,
                 "library-effects")
    workspace.open_library_section("transitions")
    _settle(application)
    _save_widget(window, _widget(workspace, "movix-feature-library"), directory,
                 "library-transitions")


def _capture_clip_and_effect(
    application: QApplication,
    workspace: WorkspaceDriver,
    window: QWidget,
    timeline: object,
    directory: Path,
) -> None:
    """Clip selection, then the applied-effect feedback on that same Clip."""

    timeline.select_clip("clip-0")
    _settle(application)
    _save_timeline(timeline, directory, "timeline-clip-selected")
    workspace.drag_library_card_to_clip(
        "effects", "blur", timeline, "clip-0",
    )
    applied = _wait_for(application, lambda: _cues(timeline, "clip_effect"))
    assert applied, "the applied effect overlay is missing"
    _settle(application)
    _save_timeline(timeline, directory, "timeline-effect-applied")
    cues = _cues(timeline, "clip_effect")
    QTest.mouseClick(
        timeline.quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        timeline.caption_cue_window_point(
            cues[0].visual_key, fraction=0.5,
        ),
    )
    _settle(application)
    _save_timeline(timeline, directory, "timeline-effect-selected")


def _place_transition(
    application: QApplication,
    workspace: WorkspaceDriver,
    timeline: object,
    directory: Path,
) -> None:
    workspace.drag_library_card_to_clip(
        "transitions", "cross_dissolve", timeline, "clip-0", edge="end",
    )
    placed = _wait_for(application, lambda: _cues(timeline, "transition"))
    assert placed, "the transition overlay is missing (media admission)"
    _settle(application)


def _capture_transition_states(
    application: QApplication,
    workspace: WorkspaceDriver,
    window: QWidget,
    timeline: object,
    directory: Path,
) -> None:
    _save_timeline(timeline, directory, "timeline-cut-normal")
    cues = _cues(timeline, "transition")
    key = cues[0].visual_key
    QTest.mouseClick(
        timeline.quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        timeline.caption_cue_window_point(key, fraction=0.5),
    )
    _settle(application)
    _save_timeline(timeline, directory, "timeline-cut-selected")
    _save_widget(window, _widget(workspace, "transitionInspectionPanel"), directory,
                 "inspector-transition")
    # The same seam at its shortest legal duration: a real slider-free path
    # through the existing frame editor keeps the evidence comparable.
    workspace.set_transition_duration(3)
    workspace.click_transition_apply()
    shortened = _wait_for(
        application,
        lambda: any(
            cue.duration.to_fraction() == Time.frames(3, RATE).to_fraction()
            for cue in _cues(timeline, "transition")
        ),
    )
    assert shortened, "the short transition did not commit"
    _settle(application)
    cues = _cues(timeline, "transition")
    QTest.mouseClick(
        timeline.quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        timeline.caption_cue_window_point(
            cues[0].visual_key, fraction=0.5,
        ),
    )
    _settle(application)
    _save_timeline(timeline, directory, "timeline-cut-short-selected")


def _capture_refused_drag(
    application: QApplication,
    workspace: WorkspaceDriver,
    window: QWidget,
    timeline: object,
    directory: Path,
) -> None:
    workspace.open_library_section("effects")
    timeline.toggle_track_lock(0)
    workspace.drag_library_card_to_clip(
        "effects", "sharpen", timeline, "clip-1", cancel=True,
    )
    _settle(application)
    _save_widget(window, _widget(workspace, "movix-feature-library"), directory,
                 "library-after-cancelled-drag")
    timeline.toggle_track_lock(0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    arguments = parser.parse_args(argv)
    directory = Path(arguments.out)
    directory.mkdir(parents=True, exist_ok=True)

    application = QApplication.instance() or QApplication(sys.argv[:1])
    work = directory / "_projects"
    work.mkdir(exist_ok=True)
    cut = _write_project(work / "cut.movix", _cut_project())

    for step in (_capture_library, _capture_clip_and_effect):
        window = None
        try:
            window, workspace, timeline = _open(application, cut)
            if step is _capture_library:
                step(application, workspace, window, directory)
            else:
                step(application, workspace, window, timeline, directory)
        finally:
            if window is not None:
                window.hide()
                window.deleteLater()
                _settle(application)

    window = None
    try:
        window, workspace, timeline = _open(application, cut)
        _place_transition(application, workspace, timeline, directory)
        _capture_transition_states(
            application, workspace, window, timeline, directory,
        )
        _capture_refused_drag(application, workspace, window, timeline, directory)
    finally:
        if window is not None:
            window.hide()
            window.deleteLater()
            _settle(application)

    # The inspection group box lives in the settings dock; keep only the one
    # region that shows the duration row so both series stay comparable.
    panel_image = directory / "inspector-transition.png"
    if panel_image.exists():
        from PySide6.QtGui import QImage

        image = QImage(str(panel_image))
        assert not image.isNull()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
