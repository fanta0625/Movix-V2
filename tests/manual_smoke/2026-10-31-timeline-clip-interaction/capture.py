"""Capture the Timeline Clip-overlay/volume-line evidence images.

The same script runs against two source trees so the "before" and "after"
series are produced by identical window, zoom and fixture conditions:

* before: a pristine `git archive HEAD` snapshot (the pre-change code),
* after:  the working tree.

Every action goes through the real Workspace (``WorkspaceWindow`` + the Qt
Quick Timeline leaf) and every image is a real ``grabWindow`` of that leaf.
Usage: ``python capture.py --out <directory>``.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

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
from tests.ui.support.composite import av_clip, video_clip

WINDOW_SIZE = (1600, 900)
ZOOM_SCALE = 2
# The leaf height follows the real dock/inspector layout, so every image is
# cropped to one fixed band (ruler + first media lane + context) to keep the
# before/after series strictly comparable.
CROP_HEIGHT = 170
RATE = FrameRate(25)
MEDIA = (
    Path(__file__).resolve().parents[3]
    / "tests"
    / "fixtures"
    / "media"
    / "av_sync_preview.mp4"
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
    for index, (start, source_start) in enumerate(((0, 25), (25, 75))):
        editor.insert_clip("track", video_clip(
            f"clip-{index}", asset.id, stream_id,
            duration=Time.frames(25, RATE),
            timeline_start=Time.frames(start, RATE),
            source_start=Time.frames(source_start, RATE),
        ))
    return project


def _composite_project() -> object:
    project = make_empty_project(
        name="Evidence composite", project_id="evidence-composite",
        edit_rate=RATE,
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
    editor.insert_clip("track", av_clip(
        "clip-av", asset.id, video_stream, audio_stream,
        duration=Time.frames(50, RATE),
    ))
    return project


def _open(application: QApplication, path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    assert window.open_project(path)
    window.resize(*WINDOW_SIZE)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    timeline.zoom_in_until_scale_at_least(ZOOM_SCALE)
    for _ in range(40):
        application.processEvents()
    return window, workspace, timeline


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


def _save(timeline: object, directory: Path, name: str) -> None:
    for _ in range(40):
        QApplication.processEvents()
    image = timeline.quick_view.grabWindow()
    image = image.copy(0, 0, image.width(), min(image.height(), CROP_HEIGHT))
    target = directory / f"{name}.png"
    image.save(str(target))
    print(f"saved {target} ({image.width()}x{image.height()})")


def _card_geometry(timeline: object) -> tuple[float, float, float, float]:
    envelope = timeline.root._input_envelope()
    card = envelope.snapshot.cards[0]
    return tuple(
        float(value)
        for value in timeline.root._card_window_geometry(card, envelope)
    )


def _capture_effects(application, workspace, timeline, directory) -> None:
    workspace.open_library_tool("effects", "blur")
    workspace.drag_library_card_to_clip(
        "effects", "blur", timeline, "clip-1",
        before_release=lambda: _save(
            timeline, directory, "effect-legal-target",
        ),
    )
    timeline.toggle_track_lock(0)
    workspace.drag_library_card_to_clip(
        "effects", "sharpen", timeline, "clip-1",
        before_release=lambda: _save(
            timeline, directory, "effect-refused-target",
        ),
    )
    timeline.toggle_track_lock(0)


def _capture_transitions(application, workspace, timeline, directory) -> None:
    workspace.drag_library_card_to_clip(
        "transitions", "cross_dissolve", timeline, "clip-0", edge="end",
    )

    def _transition_cues():
        envelope = timeline.root._input_envelope()
        if envelope is None:
            return []
        return [
            cue for cue in envelope.snapshot.caption_cues
            if cue.kind == "transition"
        ]

    cues = _wait_for(application, _transition_cues)
    assert cues, "the transition overlay is missing (media admission)"
    _save(timeline, directory, "transition-normal")
    key = cues[0].visual_key
    point = timeline.caption_cue_window_point(key, fraction=0.5)
    QTest.mouseClick(
        timeline.quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        point,
    )
    for _ in range(40):
        application.processEvents()
    _save(timeline, directory, "transition-selected")

    # A held middle drag shows the in-flight draft rectangle.
    timeline.press_caption_cue(key, fraction=0.5)
    timeline.move_drag_pointer(dx=timeline.window_pixels_for_seconds(
        Time.frames(4, RATE)
    ))
    _save(timeline, directory, "transition-dragging")
    timeline.cancel_drag_with_escape()


def _capture_volume(application, workspace, timeline, directory) -> None:
    # Wait for the real waveform cells so the audio band is shown as sampled
    # rather than as a pending placeholder.
    def _ready_waveform():
        envelope = timeline.root._input_envelope()
        if envelope is None:
            return False
        return any(
            sample.state == "ready"
            for visual in envelope.snapshot.waveform_visuals
            for sample in visual.samples
        )

    _wait_for(application, _ready_waveform, timeout=30.0)
    left, top, _width, height = _card_geometry(timeline)
    points = []
    if hasattr(timeline, "card_volume_lines"):
        lines = timeline.card_volume_lines("clip-av")
        if lines:
            points.append(timeline.card_volume_line_point("clip-av"))
    if not points:
        # Pre-change tree: hover the same audio-band position, where the line
        # would be if the feature existed.
        from PySide6.QtCore import QPoint

        band_top = top + round(height * 0.65)
        band_height = height - round(height * 0.65)
        points.append(QPoint(
            int(left + 120), int(band_top + band_height * 0.24),
        ))
    QTest.mouseMove(timeline.quick_view, points[0])
    for _ in range(40):
        application.processEvents()
    _save(timeline, directory, "composite-volume-line")
    if not hasattr(timeline, "card_volume_lines"):
        return
    from PySide6.QtCore import QPoint

    QTest.mousePress(
        timeline.quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        points[0],
    )
    timeline.process_events()
    lane = float(timeline.card_volume_lines("clip-av")[0]["laneHeight"])
    QTest.mouseMove(
        timeline.quick_view,
        QPoint(points[0].x(), round(points[0].y() - lane * 0.5)),
    )
    timeline.process_events()
    _save(timeline, directory, "composite-volume-dragging")
    QTest.keyClick(timeline.quick_view, Qt.Key.Key_Escape)
    timeline.process_events()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--only",
        choices=("effects", "transitions", "volume"),
        default=None,
    )
    arguments = parser.parse_args(argv)
    directory = Path(arguments.out)
    directory.mkdir(parents=True, exist_ok=True)

    application = QApplication.instance() or QApplication(sys.argv[:1])
    work = directory / "_projects"
    work.mkdir(exist_ok=True)
    cut = _write_project(work / "cut.movix", _cut_project())
    composite = _write_project(
        work / "composite.movix", _composite_project(),
    )

    window = None
    try:
        if arguments.only in (None, "effects"):
            window, workspace, timeline = _open(application, cut)
            _capture_effects(application, workspace, timeline, directory)
            window.hide()
            window.deleteLater()
            application.processEvents()
            window = None
        if arguments.only in (None, "transitions"):
            window, workspace, timeline = _open(application, cut)
            _capture_transitions(
                application, workspace, timeline, directory,
            )
            window.hide()
            window.deleteLater()
            application.processEvents()
            window = None
        if arguments.only in (None, "volume"):
            window, workspace, timeline = _open(application, composite)
            _capture_volume(application, workspace, timeline, directory)
    finally:
        if window is not None:
            window.hide()
            window.deleteLater()
            application.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
