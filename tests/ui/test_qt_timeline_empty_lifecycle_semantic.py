"""Semantic Workspace tests for the emptied-Timeline lifecycle (``TE-REQ-017``).

Deleting the last Clip is a user-visible state change, not only a Core cleanup:
the accepted Project stops naming a current Clip, so every surface that followed
that Clip must clear in the same refresh. These tests drive the formal
``movix`` Workspace through the existing semantic ``WorkspaceDriver`` and
``TimelineDriver``; they never call a private intent handler or write the
Project directly.
"""

from __future__ import annotations

from fractions import Fraction
import os
from pathlib import Path
import shutil
from typing import Any

import pytest

from movix.core import (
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
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes

from tests.core.support import insert_caption_track
from tests.ui.support.composite import audio_clip, av_clip, video_clip
from tests.ui.support.semantic import WorkspaceDriver

pytest.importorskip("PySide6")

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_RATE = FrameRate(30, 1)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _seconds(value: int) -> Time:
    return Time.frames(value * 30, _RATE)


def _dispose(window: object, application: object) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    window.hide()
    window.deleteLater()
    if application is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        application.processEvents()


def _session(window: Any) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _selection(window: Any) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    projection = window._command_router._projection.tab_projection(target)
    assert projection is not None
    return projection.interaction.selection


def _make_project_file(
    tmp_path: Path,
    *,
    caption_cue: bool = False,
    graphics_object: bool = False,
    filename: str = "empty-lifecycle.movix.json",
) -> Path:
    """Build a two-Media-Track project with real media plus optional payload."""

    media_path = tmp_path / "av_sync_preview.mp4"
    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        media_path,
    )
    project = Project.create(
        name="empty lifecycle",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_RATE,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="sync-asset",
        name="A/V sync preview",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media_path.resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-stream-0",
                duration=_seconds(20),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-stream-1",
                duration=_seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    if caption_cue:
        insert_caption_track(
            editor,
            track_id="track-s1",
            name="S1",
            cues=(
                CaptionCue(
                    "cue-1",
                    "hello",
                    TimeRange(_seconds(1), _seconds(2)),
                ),
            ),
        )
    if graphics_object:
        editor.add_track(
            track_id="track-g1",
            name="G1",
            kind=TrackKind.GRAPHICS,
            graphics=GraphicsTrack(
                (
                    GraphicObject(
                        "graphic-1",
                        TimeRange(_seconds(1), _seconds(2)),
                        GraphicsFade(),
                        GraphicsShapeStyle.solid(
                            GraphicsColor(10, 20, 30, 255), Fraction(1, 2)
                        ),
                    ),
                )
            ),
        )
    editor.insert_clip(
        "track-v1",
        av_clip(
            "clip-v1",
            "sync-asset",
            "video-stream-0",
            "audio-stream-1",
            duration=_seconds(2),
            timeline_start=_seconds(0),
        ),
    )
    editor.insert_clip(
        "track-a1",
        audio_clip(
            "clip-a1",
            "sync-asset",
            "audio-stream-1",
            duration=_seconds(2),
            timeline_start=_seconds(0),
        ),
    )
    editor.set_main_media_track("track-v1")
    path = tmp_path / filename
    target_context = ProjectDocumentContext(
        _flavor(), str(path.resolve()).replace("\\", "/")
    )
    path.write_bytes(project_to_bytes(project, target_context=target_context))
    return path


def _open(
    window: Any,
    application: Any,
    project_file: Path,
    *,
    expected_tracks: int,
    expected_cards: int = 2,
) -> WorkspaceDriver:
    opened = window.open_project(project_file)
    assert opened is not None
    window.resize(1_560, 900)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.track_count() == expected_tracks,
        description=f"{expected_tracks} tracks rendered",
        observe=timeline.track_count,
    )
    workspace.wait_for(
        lambda: timeline.rendered_card_count() == expected_cards,
        description=f"{expected_cards} Cards rendered",
        observe=timeline.rendered_card_count,
    )
    return workspace


def _inspector_context_is_empty(workspace: WorkspaceDriver) -> bool:
    """True when the Inspector reports the no-object context sentence."""

    text = workspace.inspector_context_text()
    return text.startswith("No object selected") or text.startswith(
        "未选择对象"
    )


def _runtime_canvas_selection(window: Any) -> tuple[str, ...]:
    """Return the accepted canvas selection membership of the active tab."""

    target = window._command_router.snapshot().current_target
    if target is None:
        return ()
    projection = window._command_router._projection.tab_projection(target)
    if projection is None:
        return ()
    selection = projection.interaction.selection
    return () if selection is None else selection.selected_clip_ids


def _clip_is_gone(window: Any, clip_id: str) -> bool:
    """True when the accepted Project no longer contains the Clip."""

    project = _session(window).observe().project
    return all(
        item.id != clip_id
        for track in project.timeline.tracks
        for item in track.items
    )


def test_last_clip_delete_clears_current_clip_and_every_following_surface(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window, qt_application, project_file, expected_tracks=2
        )
        timeline = workspace.timeline()

        timeline.select_clip("clip-a1")
        workspace.wait_for(
            lambda: "clip-a1" in timeline.selected_clip_ids(),
            description="audio Clip selected",
            observe=timeline.selected_clip_ids,
        )
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: timeline.rendered_card_count() == 1,
            description="audio Clip deleted",
            observe=timeline.rendered_card_count,
        )

        timeline.select_clip("clip-v1")
        workspace.wait_for(
            lambda: "clip-v1" in timeline.selected_clip_ids(),
            description="video Clip selected",
            observe=timeline.selected_clip_ids,
        )
        assert workspace.inspector_context_text() == ""

        timeline.press_delete_key()
        workspace.wait_for(
            lambda: _session(window).observe().project.timeline.tracks == (),
            description="empty Timeline cleanup",
            observe=lambda: len(
                _session(window).observe().project.timeline.tracks
            ),
        )
        workspace.wait_for(
            lambda: timeline.rendered_card_count() == 0,
            description="no card rendered",
            observe=timeline.rendered_card_count,
        )
        workspace.wait_for(
            lambda: timeline.track_count() == 0,
            description="no lane rendered",
            observe=timeline.track_count,
        )
        # Filmstrip and waveform live inside Cards, so the emptied Timeline must
        # have neither an image nor an overlay leaf left to paint.
        assert timeline.filmstrip_image_states() == ()
        assert timeline.drag_overlay_visual_keys() == ()

        project = _session(window).observe().project
        assert project.sequence.main_media_track_id is None
        selection = _selection(window)
        assert selection is not None
        assert selection.selected_clip_ids == ()
        assert selection.primary_clip_id is None
        assert timeline.selected_clip_ids() == ()
        workspace.wait_for(
            lambda: "video" not in workspace.inspector_visible_categories()
            and "effects" not in workspace.inspector_visible_categories(),
            description="Inspector object context cleared",
            observe=workspace.inspector_visible_categories,
        )
        assert _inspector_context_is_empty(workspace)
        assert _runtime_canvas_selection(window) == ()

        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.rendered_card_count() == 1,
            description="Undo restores the second deleted Clip",
            observe=timeline.rendered_card_count,
        )
        restored = _session(window).observe().project
        assert restored.sequence.main_media_track_id == "track-v1"
        assert [track.id for track in restored.timeline.tracks] == [
            "track-v1",
        ]
        restored_main = restored.timeline.get_track("track-v1")
        assert [item.id for item in restored_main.items] == ["clip-v1"]
        # Undo restores content, not an implicit selection: the selection the
        # delete cleared stays empty instead of naming a Clip the user never
        # selected again. The emptied audio Track is restored empty as well.
        restored_selection = _selection(window)
        assert restored_selection is not None
        assert restored_selection.selected_clip_ids == ()
        assert _inspector_context_is_empty(workspace)

        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.rendered_card_count() == 0,
            description="Redo clears again",
            observe=timeline.rendered_card_count,
        )
        assert _session(window).observe().project.timeline.tracks == ()
        assert _inspector_context_is_empty(workspace)
    finally:
        _dispose(window, qt_application)



def test_last_clip_delete_survives_save_and_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window, qt_application, project_file, expected_tracks=2
        )
        timeline = workspace.timeline()
        for clip_id, remaining in (("clip-a1", 1), ("clip-v1", 0)):
            timeline.select_clip(clip_id)
            workspace.wait_for(
                lambda clip_id=clip_id: clip_id in timeline.selected_clip_ids(),
                description=f"{clip_id} selected",
                observe=timeline.selected_clip_ids,
            )
            timeline.press_delete_key()
            workspace.wait_for(
                lambda remaining=remaining: (
                    timeline.rendered_card_count() == remaining
                ),
                description=f"{clip_id} deleted",
                observe=timeline.rendered_card_count,
            )
        workspace.save_current_project()

        # Reopen the saved bytes in a second real Workspace while the first one
        # stays alive: the reopened tab must not re-create a Track, a main
        # identity or a current Clip from the pre-delete document.
        reopened_window = WorkspaceWindow()
        try:
            reopened = _open(
                reopened_window,
                qt_application,
                project_file,
                expected_tracks=0,
                expected_cards=0,
            )
            reopened_timeline = reopened.timeline()
            assert reopened_timeline.rendered_card_count() == 0
            project = _session(reopened_window).observe().project
            assert project.timeline.tracks == ()
            assert project.sequence.main_media_track_id is None
            assert _selection(reopened_window).selected_clip_ids == ()
        finally:
            _dispose(reopened_window, qt_application)
    finally:
        _dispose(window, qt_application)


def test_last_clip_delete_keeps_caption_and_graphics_payload_lanes(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Only empty Tracks are cleared; owned cue/object content survives."""

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(
        tmp_path, caption_cue=True, graphics_object=True
    )
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window, qt_application, project_file, expected_tracks=4
        )
        timeline = workspace.timeline()
        cue_keys = timeline.rendered_caption_cue_keys()
        assert cue_keys

        for clip_id in ("clip-a1", "clip-v1"):
            timeline.select_clip(clip_id)
            workspace.wait_for(
                lambda clip_id=clip_id: clip_id in timeline.selected_clip_ids(),
                description=f"{clip_id} selected",
                observe=timeline.selected_clip_ids,
            )
            timeline.press_delete_key()
            workspace.wait_for(
                lambda clip_id=clip_id: _clip_is_gone(window, clip_id),
                description=f"{clip_id} deleted",
            )

        project = _session(window).observe().project
        assert [track.id for track in project.timeline.tracks] == [
            "track-s1",
            "track-g1",
        ]
        assert project.sequence.main_media_track_id is None
        caption_track = project.timeline.get_track("track-s1")
        assert [cue.id for cue in caption_track.caption_cues] == ["cue-1"]
        assert [
            item.id
            for item in project.timeline.get_track("track-g1").graphics_objects
        ] == ["graphic-1"]
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="payload lanes still rendered",
            observe=timeline.track_count,
        )
        assert timeline.visible_track_ids() == ("track-g1", "track-s1")
        assert timeline.rendered_card_count() == 0
        assert timeline.rendered_caption_cue_keys() == cue_keys
        assert _selection(window).selected_clip_ids == ()
        assert _inspector_context_is_empty(workspace)

        timeline.click_undo()
        workspace.wait_for(
            lambda: _clip_is_gone(window, "clip-v1") is False,
            description="Undo restores the deleted Entry",
        )
        restored = _session(window).observe().project
        assert restored.sequence.main_media_track_id == "track-v1"
        assert [track.id for track in restored.timeline.tracks] == [
            "track-v1",
            "track-s1",
            "track-g1",
        ]
    finally:
        _dispose(window, qt_application)



def test_deleting_last_clip_removes_its_lane_and_clears_current_clip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An emptied Track disappears even while another Track owns Clips."""

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window, qt_application, project_file, expected_tracks=2
        )
        timeline = workspace.timeline()
        before = _session(window).observe().project
        assert [track.id for track in before.timeline.tracks] == [
            "track-v1",
            "track-a1",
        ]

        timeline.select_clip("clip-a1")
        workspace.wait_for(
            lambda: "clip-a1" in timeline.selected_clip_ids(),
            description="audio Clip selected",
            observe=timeline.selected_clip_ids,
        )
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: timeline.visible_track_ids() == ("track-v1",),
            description="empty audio Track removed",
        )

        after = _session(window).observe().project
        assert [track.id for track in after.timeline.tracks] == ["track-v1"]
        assert after.sequence.main_media_track_id == "track-v1"
        assert timeline.visible_track_ids() == ("track-v1",)
        assert timeline.rendered_card_count() == 1
        selection = _selection(window)
        assert selection.selected_clip_ids == ()
        assert selection.primary_clip_id is None
        assert timeline.selected_clip_ids() == ()
        assert "video" not in workspace.inspector_visible_categories()
        assert _inspector_context_is_empty(workspace)
        assert _session(window).observe().editing.history.entry_count == 1
        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.visible_track_ids() == ("track-v1", "track-a1"),
            description="Undo restores the deleted Track and Clip",
            observe=timeline.visible_track_ids,
        )
        assert timeline.rendered_card_count() == 2
        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.visible_track_ids() == ("track-v1",),
            description="Redo removes the emptied Track again",
            observe=timeline.visible_track_ids,
        )

    finally:
        _dispose(window, qt_application)


def test_video_clip_moved_into_an_empty_media_lane_rebands_it(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An empty Media lane's band follows its content, not persisted state."""

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window, qt_application, project_file, expected_tracks=2
        )
        timeline = workspace.timeline()
        timeline.add_audio_track(0)
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="new empty Media lane created",
            observe=timeline.track_count,
        )
        empty_track_id = (
            _session(window).observe().project.timeline.tracks[-1].id
        )
        assert timeline.magnetic_button_active(
            timeline.track_index(empty_track_id)
        ) is False

        # A video-bearing Media Track belongs to the video band, so the lane
        # moves above the main lane once a video Clip is placed in it.
        media = workspace.media_panel()
        media.scroll_asset_grid_to_bottom()
        dropped_at = timeline.lane_global_point(
            timeline.track_index(empty_track_id), Time.seconds(2)
        )
        workspace.drag_media_asset_to_timeline("sync-asset", dropped_at)
        workspace.wait_for(
            lambda: bool(
                _session(window)
                .observe()
                .project.timeline.get_track(empty_track_id)
                .items
            ),
            description="video Clip placed into the empty lane",
        )
        workspace.wait_for(
            lambda: timeline.visible_track_ids() == (
                empty_track_id, "track-v1", "track-a1"
            ),
            description="video lane re-banded above the main lane",
            observe=timeline.visible_track_ids,
        )
        moved = _session(window).observe().project
        # Only the presentation order changed; the persistent order and the
        # main Media identity are untouched.
        assert [track.id for track in moved.timeline.tracks] == [
            "track-v1",
            "track-a1",
            empty_track_id,
        ]
        assert moved.sequence.main_media_track_id == "track-v1"
        assert timeline.rendered_card_count() == 3
        assert timeline.main_badge_visible(timeline.track_index("track-v1"))

        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.visible_track_ids() == (
                "track-v1", "track-a1", empty_track_id
            ),
            description="Undo restores the intentionally empty lane",
            observe=timeline.visible_track_ids,
        )
        restored = _session(window).observe().project
        assert not restored.timeline.get_track(empty_track_id).items
        assert timeline.main_badge_visible(timeline.track_index("track-v1"))
    finally:
        _dispose(window, qt_application)
