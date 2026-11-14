"""Real-control Qt proof of the presentation-only Timeline lane order.

``TE-REQ-014``/``TE-REQ-015``: secondary video lanes render above the main Media
lane, audio-only Media lanes below it, dedicated Graphics lanes under the audio
band and Caption lanes at the very bottom. The order is a projection of the one
Project graph: Track identities, hit testing, the header menu, Set Main Track,
Undo/Redo and Save/Reopen all keep operating on the real ``track_id``.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from movix.app import CommandId, SaveWorkspaceProjectRequest  # noqa: E402
from movix.app import WorkspaceCommandInvocation  # noqa: E402
from movix.core import (  # noqa: E402
    AudioStream,
    CaptionCue,
    ContainerStreamBinding,
    FrameRate,
    GraphicObject,
    GraphicsColor,
    GraphicsFade,
    GraphicsShapeStyle,
    GraphicsTrack,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import AudioElement, Clip, ClipCompositing, VideoElement  # noqa: E402
from movix.core._project_codec import project_to_bytes  # noqa: E402

from tests.core.support import (  # noqa: E402
    insert_caption_track,
    project_document_context,
)
from tests.ui.support import WorkspaceDriver  # noqa: E402

_RATE = FrameRate(25)
_SECOND = TimeRange(Time.zero(), Time.seconds(1))


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _project(path: Path, *, graphics: bool = False) -> Project:
    project = Project.create(
        name="Lane order",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-lane-order",
        sequence_id="sequence-lane-order",
        timeline_id="timeline-lane-order",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(), str((path.parent / "camera.mov").resolve()).replace("\\", "/")
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a"),
    )
    editor = project.edit_timeline("timeline-lane-order")
    editor.add_track(track_id="track-main", name="V1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-overlay", name="V2", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-audio", name="A1", kind=TrackKind.MEDIA)
    insert_caption_track(
        editor,
        track_id="track-caption",
        name="S1",
        cues=(
            CaptionCue(
                "cue-1", "hello", TimeRange(Time.seconds(0), Time.seconds(1))
            ),
        ),
    )
    if graphics:
        editor.add_track(
            track_id="track-graphics",
            name="G1",
            kind=TrackKind.GRAPHICS,
            graphics=GraphicsTrack(
                (
                    GraphicObject(
                        "graphic-1",
                        TimeRange(Time.seconds(0), Time.seconds(1)),
                        GraphicsFade(),
                        GraphicsShapeStyle.solid(
                            GraphicsColor(10, 20, 30, 255), Fraction(1, 2)
                        ),
                    ),
                )
            ),
        )
    editor.set_main_media_track("track-main")
    editor.insert_clip(
        "track-main",
        Clip(
            "clip-main",
            "Main",
            _SECOND,
            (
                VideoElement(
                    "clip-main-v", "asset-1", "stream-v", _SECOND, _SECOND
                ),
            ),
            primary_element_id="clip-main-v",
            compositing=ClipCompositing(),
        ),
    )
    editor.insert_clip(
        "track-overlay",
        Clip(
            "clip-overlay",
            "Overlay",
            TimeRange(Time.seconds(2), Time.seconds(1)),
            (
                VideoElement(
                    "clip-overlay-v", "asset-1", "stream-v", _SECOND, _SECOND
                ),
            ),
            primary_element_id="clip-overlay-v",
            compositing=ClipCompositing(),
        ),
    )
    editor.insert_clip(
        "track-audio",
        Clip(
            "clip-audio",
            "Audio",
            TimeRange(Time.seconds(4), Time.seconds(1)),
            (
                AudioElement(
                    "clip-audio-a", "asset-1", "stream-a", _SECOND, _SECOND
                ),
            ),
            primary_element_id="clip-audio-a",
        ),
    )
    return project


def _write(path: Path, project: Project | None = None) -> Path:
    context = project_document_context(path)
    path.write_bytes(
        project_to_bytes(project or _project(path), target_context=context)
    )
    return path


def _session(window: object):
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def _open(window: object, application: object, path: Path, *, tracks: int = 4):
    assert window.open_project(path) is not None
    window.resize(1_560, 900)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.track_count() == tracks,
        description=f"{tracks} rendered lanes",
        observe=timeline.track_count,
    )
    return workspace, timeline


def _dispose(window: object, application: object) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    window.hide()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()


def _display_order(timeline) -> tuple[str, ...]:
    projection = timeline.root._render_owner.projection
    return tuple(
        projection._resolve_track_target(track.visual_key).track_id
        for track in timeline.rendered_tracks()
    )


def test_secondary_video_audio_and_caption_lanes_render_in_presentation_order(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline = _open(
            window, qt_application, _write(tmp_path / "order.movix")
        )
        assert _display_order(timeline) == (
            "track-overlay",
            "track-main",
            "track-audio",
            "track-caption",
        )
        # Core order is untouched by the presentation regrouping.
        assert [
            track.id for track in _session(window).observe().project.timeline.tracks
        ] == ["track-main", "track-overlay", "track-audio", "track-caption"]
        lanes = timeline.rendered_tracks()
        assert [lane.geometry.height for lane in lanes] == [
            Fraction(64),
            Fraction(80),
            Fraction(56),
            Fraction(48),
        ]
        # The main lane keeps its identity badge and its tallest lane height
        # even though it is no longer the first rendered lane.
        assert timeline.main_badge_visible(1) is True
        assert timeline.main_badge_visible(0) is False
        # A real card click still resolves the Clip of that lane.
        timeline.select_clip("clip-overlay")
        assert timeline.selected_clip_ids() == ("clip-overlay",)
        timeline.select_clip("clip-audio")
        assert timeline.selected_clip_ids() == ("clip-audio",)
    finally:
        _dispose(window, qt_application)


def test_graphics_lane_sits_above_the_caption_lane_and_below_audio(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = tmp_path / "graphics.movix"
        workspace, timeline = _open(
            window,
            qt_application,
            _write(path, _project(path, graphics=True)),
            tracks=5,
        )
        assert _display_order(timeline) == (
            "track-overlay",
            "track-main",
            "track-audio",
            "track-graphics",
            "track-caption",
        )
        assert timeline.track_kind(3) == "graphics"
        assert timeline.track_kind(4) == "caption"
    finally:
        _dispose(window, qt_application)


def test_set_main_media_track_repins_the_lane_and_undo_restores_it(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline = _open(
            window, qt_application, _write(tmp_path / "main.movix")
        )
        session = _session(window)
        assert _display_order(timeline)[0] == "track-overlay"
        timeline.set_main_track(0)
        workspace.wait_for(
            lambda: session.observe().project.sequence.main_media_track_id
            == "track-overlay",
            description="main lane identity switches",
            observe=lambda: (
                session.observe().project.sequence.main_media_track_id
            ),
        )
        workspace.wait_for(
            lambda: _display_order(timeline)
            == ("track-main", "track-overlay", "track-audio", "track-caption"),
            description="the new main lane is pinned last in the video band",
            observe=lambda: _display_order(timeline),
        )
        assert [
            track.id for track in session.observe().project.timeline.tracks
        ] == ["track-main", "track-overlay", "track-audio", "track-caption"]

        timeline.click_undo()
        workspace.wait_for(
            lambda: session.observe().project.sequence.main_media_track_id
            == "track-main",
            description="undo restores the previous main lane",
            observe=lambda: (
                session.observe().project.sequence.main_media_track_id
            ),
        )
        workspace.wait_for(
            lambda: _display_order(timeline)
            == ("track-overlay", "track-main", "track-audio", "track-caption"),
            description="undo restores the previous lane order",
            observe=lambda: _display_order(timeline),
        )
    finally:
        _dispose(window, qt_application)


def _two_band_project(path: Path) -> Project:
    """Two secondary video lanes and two audio lanes around one main lane."""

    project = _project(path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-overlay-2", name="V3", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "track-overlay-2",
        Clip(
            "clip-overlay-2",
            "Overlay 2",
            TimeRange(Time.seconds(6), Time.seconds(1)),
            (
                VideoElement(
                    "clip-overlay-2-v", "asset-1", "stream-v", _SECOND, _SECOND
                ),
            ),
            primary_element_id="clip-overlay-2-v",
            compositing=ClipCompositing(),
        ),
    )
    editor.add_track(track_id="track-audio-2", name="A2", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "track-audio-2",
        Clip(
            "clip-audio-2",
            "Audio 2",
            TimeRange(Time.seconds(8), Time.seconds(1)),
            (
                AudioElement(
                    "clip-audio-2-a", "asset-1", "stream-a", _SECOND, _SECOND
                ),
            ),
            primary_element_id="clip-audio-2-a",
        ),
    )
    return project


def test_header_move_reorders_inside_one_band_with_core_ordinals(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = tmp_path / "bands.movix"
        workspace, timeline = _open(
            window, qt_application, _write(path, _two_band_project(path)),
            tracks=6,
        )
        session = _session(window)
        # Core order: main, V2, A1, caption, V3, A2.
        assert [
            track.id for track in session.observe().project.timeline.tracks
        ] == [
            "track-main",
            "track-overlay",
            "track-audio",
            "track-caption",
            "track-overlay-2",
            "track-audio-2",
        ]
        assert _display_order(timeline) == (
            "track-overlay-2",
            "track-overlay",
            "track-main",
            "track-audio",
            "track-audio-2",
            "track-caption",
        )
        entry_count = session.observe().editing.history.entry_count

        # Move the top secondary video lane down: one real menu action, one
        # history entry, and the swap must use Core indices inside the band.
        timeline.move_track_down(0)
        workspace.wait_for(
            lambda: _display_order(timeline)[:2]
            == ("track-overlay", "track-overlay-2"),
            description="the two secondary video lanes swap",
            observe=lambda: _display_order(timeline),
        )
        reordered = session.observe()
        assert reordered.editing.history.entry_count == entry_count + 1
        assert [
            track.id for track in reordered.project.timeline.tracks
        ] == [
            "track-main",
            "track-overlay-2",
            "track-overlay",
            "track-audio",
            "track-caption",
            "track-audio-2",
        ]
        # The main lane stays pinned below every secondary video lane, the new
        # top layer is the lane shown first, and each Clip still resolves to its
        # own Track identity.
        assert _display_order(timeline) == (
            "track-overlay",
            "track-overlay-2",
            "track-main",
            "track-audio",
            "track-audio-2",
            "track-caption",
        )
        timeline.select_clip("clip-overlay-2")
        assert timeline.selected_clip_ids() == ("clip-overlay-2",)

        timeline.click_undo()
        workspace.wait_for(
            lambda: _display_order(timeline)[:2]
            == ("track-overlay-2", "track-overlay"),
            description="undo restores the lane order",
            observe=lambda: _display_order(timeline),
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _display_order(timeline)[:2]
            == ("track-overlay", "track-overlay-2"),
            description="redo restores the swapped lane order",
            observe=lambda: _display_order(timeline),
        )
    finally:
        _dispose(window, qt_application)


def test_lane_order_survives_save_and_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "roundtrip.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline = _open(window, qt_application, path)
        # One real edit makes the document dirty, so Save has work to publish.
        timeline.rename_track(0, "Overlay")
        workspace.wait_for(
            lambda: _session(window).observe().state.is_dirty is True,
            description="the rename marks the document dirty",
            observe=lambda: _session(window).observe().state.is_dirty,
        )
        router = window._command_router
        target = router.snapshot().current_target
        assert target is not None
        save = router.dispatch(
            WorkspaceCommandInvocation(
                f"save-{os.urandom(4).hex()}",
                CommandId.DOCUMENT_SAVE,
                router.snapshot().workspace_revision,
                target=target,
                payload=SaveWorkspaceProjectRequest(
                    target.tab_id,
                    target.session_id,
                    target.expected_tab_revision,
                    target.expected_session_revision,
                    target.expected_project_revision,
                ),
            )
        )
        assert save.status.value == "executed"
        assert _session(window).observe().state.is_dirty is False
    finally:
        _dispose(window, qt_application)

    reopened = WorkspaceWindow()
    try:
        workspace, timeline = _open(reopened, qt_application, path)
        assert _display_order(timeline) == (
            "track-overlay",
            "track-main",
            "track-audio",
            "track-caption",
        )
        assert [
            track.id
            for track in _session(reopened).observe().project.timeline.tracks
        ] == ["track-main", "track-overlay", "track-audio", "track-caption"]
    finally:
        _dispose(reopened, qt_application)
