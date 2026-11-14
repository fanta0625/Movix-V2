"""Semantic Qt tests for the main video Track identity and magnetic edits.

Covers the ``TE-REQ-095``-``TE-REQ-112`` product path through real Qt controls:
track-header main badge and menu, the session-only magnetic toggle, magnetic
Media Panel drop, main-Track Move/reorder, Delete and end Trim, plus
Undo/Redo and Save/Reopen.
"""

from __future__ import annotations

from fractions import Fraction
import os
from pathlib import Path
import shutil
import time
from typing import Any

import pytest

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core import Project
from movix.core._project_codec import (
    project_from_bytes,
    project_to_bytes,
)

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


def _make_project_file(
    tmp_path: Path,
    *,
    main_track: bool = True,
    linked: bool = False,
    extra_video_track: bool = False,
    straddling_audio: bool = False,
    overlay: bool = True,
    secondary_pair: bool = False,
    paired_secondary: bool = False,
    paired_main_tail: bool = False,
    caption_track: bool = False,
    filename: str = "magnetic.movix.json",
) -> Path:
    """Build a v0.5 composite project with the requested magnetic shapes."""

    media_path = tmp_path / "av_sync_preview.mp4"
    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        media_path,
    )
    project = Project.create(
        name="magnetic",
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
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    if extra_video_track:
        editor.add_track(name="V3", kind=TrackKind.MEDIA, track_id="track-v3")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    if caption_track:
        insert_caption_track(editor, track_id="track-s1", name="S1")
    if paired_secondary:
        editor.add_track(name="A2", kind=TrackKind.MEDIA, track_id="track-a2")
        editor.insert_clip(
            "track-v2",
            av_clip(
                "secondary-video",
                "sync-asset",
                "video-stream-0",
                "audio-stream-1",
                duration=_seconds(2),
                timeline_start=_seconds(20),
            ),
        )
    if linked:
        editor.insert_clip(
            "track-v1",
            av_clip(
                "linked-video",
                "sync-asset",
                "video-stream-0",
                "audio-stream-1",
                duration=_seconds(2),
                timeline_start=_seconds(0),
            ),
        )
    else:
        editor.insert_clip(
            "track-v1",
            video_clip(
                "clip-a",
                "sync-asset",
                "video-stream-0",
                duration=_seconds(3),
                timeline_start=_seconds(0),
            ),
        )
    for clip_id, start, duration in (
        ("clip-b", 3, 4),
        ("clip-c", 7, 2),
    ):
        if paired_main_tail and clip_id == "clip-b":
            editor.insert_clip(
                "track-v1",
                av_clip(
                    "main-tail-video",
                    "sync-asset",
                    "video-stream-0",
                    "audio-stream-1",
                    duration=_seconds(duration),
                    timeline_start=_seconds(start),
                ),
            )
            continue
        editor.insert_clip(
            "track-v1",
            video_clip(
                clip_id,
                "sync-asset",
                "video-stream-0",
                duration=_seconds(duration),
                timeline_start=_seconds(start),
            ),
        )
    if overlay:
        editor.insert_clip(
            "track-v2",
            video_clip(
                "overlay-downstream",
                "sync-asset",
                "video-stream-0",
                duration=_seconds(2),
                timeline_start=_seconds(7),
            ),
        )
    if secondary_pair:
        editor.insert_clip(
            "track-v2",
            video_clip(
                "secondary-head",
                "sync-asset",
                "video-stream-0",
                duration=_seconds(4),
                timeline_start=_seconds(3),
            ),
        )
    if straddling_audio:
        editor.insert_clip(
            "track-a1",
            audio_clip(
                "straddling-audio",
                "sync-asset",
                "audio-stream-1",
                duration=_seconds(3),
                timeline_start=_seconds(6),
            ),
        )
    if main_track:
        editor.set_main_media_track("track-v1")
    path = tmp_path / filename
    target_context = ProjectDocumentContext(
        _flavor(), str(path.resolve()).replace("\\", "/")
    )
    path.write_bytes(
        project_to_bytes(project, target_context=target_context)
    )
    return path


def _session(window: Any) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _starts(window: Any, track_id: str) -> dict[str, Time]:
    project = _session(window).observe().project
    return {
        item.id: item.timeline_range.start
        for item in project.timeline.get_track(track_id).items
    }


def _wait_for_render_ready(
    workspace: WorkspaceDriver,
    timeline: Any,
    *,
    stable_ms: float = 150.0,
    timeout_ms: int = 5_000,
) -> None:
    """Wait until the accepted Timeline render generation stops advancing.

    A gesture started while a render is in flight is cancelled when that render
    lands (``publish_drag_overlay`` rejects a stale generation). The tests wait
    for an explicit quiescent generation instead of sleeping or silently
    retrying the gesture, so a real product regression cannot be masked.
    """

    adapter = timeline.root
    state: dict[str, Any] = {"generation": None, "since": None}

    def settled() -> bool:
        envelope = adapter._input_envelope()
        current = None if envelope is None else envelope.render_generation
        now = time.monotonic()
        if current is None:
            state["generation"] = None
            state["since"] = None
            return False
        if current != state["generation"]:
            state["generation"] = current
            state["since"] = now
            return False
        return (
            state["since"] is not None
            and (now - state["since"]) * 1_000.0 >= stable_ms
        )

    workspace.wait_for(
        settled,
        description="a quiescent Timeline render generation",
        observe=lambda: state["generation"],
        timeout_ms=timeout_ms,
    )


def _begin_body_move(
    workspace: WorkspaceDriver,
    timeline: Any,
    clip_id: str,
    *,
    target_index: int | None = None,
    dx: float = 0.0,
) -> None:
    """Start exactly one body-move gesture and assert its ghost armed."""

    _wait_for_render_ready(workspace, timeline)
    timeline.press_clip_body(clip_id)
    if target_index is None:
        timeline.move_drag_pointer(dx=dx)
    else:
        timeline.move_drag_pointer_to_track(target_index, dx=dx)
    assert timeline.root.has_active_drag is True
    assert timeline.drag_overlay_geometries(), "move ghost did not arm"


def _card_x(timeline: Any, visual_key: str) -> float:
    return timeline.rendered_card_geometry(visual_key)["x"]


def _wait_for_card_x(
    workspace: WorkspaceDriver,
    timeline: Any,
    visual_key: str,
    expected_x: float,
    *,
    timeout_ms: int = 2_000,
) -> None:
    """Wait until the real QML card settles at its preview position."""

    workspace.wait_for(
        lambda: abs(_card_x(timeline, visual_key) - expected_x) <= 1.0,
        description=f"card {visual_key} to move to {expected_x}",
        observe=lambda: _card_x(timeline, visual_key),
        timeout_ms=timeout_ms,
    )


def _inserted_duration(window: Any, clip_id: str) -> Time:
    project = _session(window).observe().project
    item = project.timeline.get_clip(clip_id)
    return item.timeline_range.duration


def _open(
    window: Any,
    application: Any,
    project_file: Path,
    *,
    expected_tracks: int = 3,
) -> WorkspaceDriver:
    opened = window.open_project(project_file)
    assert opened is not None
    # The left activity column is full height, so the timeline is narrower
    # than the window; keep the same editing canvas width the drag suites
    # were written against.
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
    # Wait for an explicit quiescent render before any gesture, so the first
    # press is never cancelled by a late render generation.
    _wait_for_render_ready(workspace, timeline)
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1, 1):
        timeline.root._propose_horizontal_scale(Fraction(1, 1))
        workspace.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
        _wait_for_render_ready(workspace, timeline)
    return workspace


def test_semantic_main_track_badge_menu_undo_redo_save_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, main_track=False)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)

        assert _session(window).observe().project.sequence.main_media_track_id is None
        v1_index = timeline.track_index("track-v1")
        assert timeline.main_badge_visible(v1_index) is False
        # Every MEDIA Track carries its own magnetic switch, independent of the
        # main identity, so V1 shows it before a main Track is designated.
        assert timeline.magnetic_button_visible(v1_index) is True

        timeline.set_main_track(v1_index)
        workspace.wait_for(
            lambda: timeline.main_badge_visible(
                timeline.track_index("track-v1")
            )
            is True,
            description="main badge appears",
            observe=lambda: timeline.main_badge_visible(
                timeline.track_index("track-v1")
            ),
        )
        assert _session(window).observe().project.sequence.main_media_track_id == (
            "track-v1"
        )
        assert timeline.main_badge_text(
            timeline.track_index("track-v1")
        ) in {"MAIN", "主轨"}
        assert timeline.magnetic_button_visible(
            timeline.track_index("track-v1")
        ) is True
        assert timeline.magnetic_button_visible(
            timeline.track_index("track-v2")
        ) is True
        assert timeline.magnetic_enabled() is True

        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.main_badge_visible(
                timeline.track_index("track-v1")
            )
            is False,
            description="undo clears main badge",
            observe=lambda: timeline.main_badge_visible(
                timeline.track_index("track-v1")
            ),
        )
        assert _session(window).observe().project.sequence.main_media_track_id is None

        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.main_badge_visible(
                timeline.track_index("track-v1")
            )
            is True,
            description="redo restores main badge",
            observe=lambda: timeline.main_badge_visible(
                timeline.track_index("track-v1")
            ),
        )

        window._actions["save"].trigger()
        qt_application.processEvents()
        context = ProjectDocumentContext(
            _flavor(), str(project_file.resolve()).replace("\\", "/")
        )
        persisted = project_from_bytes(
            project_file.read_bytes(),
            source_context=context,
        )
        assert persisted.sequence.main_media_track_id == "track-v1"

        timeline.clear_main_track(timeline.track_index("track-v1"))
        workspace.wait_for(
            lambda: timeline.main_badge_visible(
                timeline.track_index("track-v1")
            )
            is False,
            description="clear main track removes badge",
            observe=lambda: timeline.main_badge_visible(
                timeline.track_index("track-v1")
            ),
        )
        assert _session(window).observe().project.sequence.main_media_track_id is None
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
@pytest.mark.parametrize("action", ["enter", "escape", "close", "confirm"])
def test_custom_main_track_dialog_safe_keyboard_and_layout(
    qt_application: Any, tmp_path: Path, locale: str, action: str,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QToolButton

    from movix.ui.qt._message_dialog import _DialogAction, _MessageDialog
    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner
    from tests.ui.support.semantic import QtSemanticDriver

    theme = _QtSemanticThemeOwner(application=qt_application)
    translation = _QtTranslationOwner(
        application=qt_application, _locale_name=locale,
    )
    from PySide6.QtCore import QCoreApplication

    tr = lambda text: QCoreApplication.translate("WorkspaceWindow", text)
    dialog = _MessageDialog(
        None, title=tr("Set Main Track"),
        message=tr(
            "This track will become the main track. All clips on this "
            "track will be arranged consecutively from the start, "
            "without gaps. Continue?"
        ),
        actions=(
            _DialogAction("cancel", tr("Cancel"), accept=False),
            _DialogAction("confirm", tr("Confirm"), primary=True),
        ),
        default="cancel",
    )
    driver = QtSemanticDriver(dialog, application=qt_application)
    try:
        dialog.show()
        driver.process_events()
        assert dialog.windowFlags() & Qt.WindowType.FramelessWindowHint
        assert driver.layout_violations() == ()
        cancel = dialog.findChild(
            QPushButton, "movix-message-dialog-cancel",
        )
        assert cancel.hasFocus()
        assert cancel.isDefault()
        if locale == "zh_CN":
            message = dialog.findChild(
                QLabel, "movix-message-dialog-message",
            )
            assert "紧挨着" in message.text()
        assert dialog.grab().save(str(tmp_path / "confirmation.png"))
        if action in ("enter", "escape"):
            key = (
                Qt.Key.Key_Return if action == "enter" else Qt.Key.Key_Escape
            )
            QTest.keyClick(dialog, key)
        elif action == "close":
            QTest.mouseClick(
                dialog.findChild(QToolButton, "movix-message-dialog-close"),
                Qt.MouseButton.LeftButton,
            )
        else:
            QTest.mouseClick(
                dialog.findChild(QPushButton, "movix-message-dialog-confirm"),
                Qt.MouseButton.LeftButton,
            )
        driver.process_events()
        expected = (
            QDialog.DialogCode.Accepted if action == "confirm"
            else QDialog.DialogCode.Rejected
        )
        assert dialog.result() == expected
        assert not dialog.isVisible()
    finally:
        dialog.close()
        translation.close()
        theme._restore_application_visuals()


def test_main_track_confirmation_cancel_and_gap_compaction(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, secondary_pair=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        before = _session(window).observe().state
        original_main = _starts(window, "track-v1")
        original_secondary = _starts(window, "track-v2")
        v2_index = timeline.track_index("track-v2")
        timeline.set_main_track(v2_index, accept=False)
        assert _session(window).observe().state == before
        assert _starts(window, "track-v1") == original_main
        assert _starts(window, "track-v2") == original_secondary
        timeline.set_main_track(v2_index)
        workspace.wait_for(
            lambda: _session(window).observe().project.sequence
            .main_media_track_id == "track-v2",
            description="confirmed main-track switch and compaction",
        )
        assert _starts(window, "track-v2") == {
            "secondary-head": Time.zero(),
            "overlay-downstream": Time.seconds(4),
        }
        assert _starts(window, "track-v1") == original_main
        timeline.click_undo()
        workspace.wait_for(
            lambda: _starts(window, "track-v2") == original_secondary,
            description="undo restores all original gaps",
        )
        assert _session(window).observe().project.sequence.main_media_track_id == (
            "track-v1"
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _starts(window, "track-v2")["secondary-head"] == Time.zero(),
            description="redo restores compacted main track",
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_toggle_is_session_only(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        before_revision = session.observe().state.project_revision

        assert timeline.magnetic_enabled() is True
        main_index = timeline.track_index("track-v1")
        assert timeline.magnetic_button_active(main_index) is True
        timeline.toggle_magnetic(main_index)
        workspace.wait_for(
            lambda: timeline.magnetic_enabled() is False,
            description="magnetic toggle turns off",
            observe=timeline.magnetic_enabled,
        )
        assert timeline.magnetic_button_active(main_index) is False
        assert session.observe().state.project_revision == before_revision

        timeline.toggle_magnetic(main_index)
        workspace.wait_for(
            lambda: timeline.magnetic_enabled() is True,
            description="magnetic toggle turns back on",
            observe=timeline.magnetic_enabled,
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_delete_compacts_main_and_sync_locked(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()

        timeline.select_clip("clip-b")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-c") == _seconds(3),
            description="magnetic delete compacts main track",
            observe=lambda: _starts(window, "track-v1"),
        )
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(3)

        timeline.click_undo()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-c") == _seconds(7),
            description="undo restores deleted clip",
            observe=lambda: _starts(window, "track-v1"),
        )
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_delete_last_clip_clears_all_tracks_and_main_identity(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-017``/``TE-SC-040``: deleting the last Clip clears the Tracks.

    While any Clip remains, the Tracks with content and unrelated empty Tracks
    stay; the delete that leaves no Clip at all removes every Track and the
    main video Track identity in one history entry. Undo restores them and
    Redo clears again.
    """

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, overlay=False)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        assert timeline.track_count() == 3

        for clip_id in ("clip-a", "clip-b"):
            timeline.select_clip(clip_id)
            timeline.press_delete_key()
            workspace.wait_for(
                lambda c=clip_id: c not in _starts(window, "track-v1"),
                description=f"magnetic delete removes {clip_id}",
                observe=lambda: _starts(window, "track-v1"),
            )
        # A Clip remains, so every Track is kept.
        assert len(_starts(window, "track-v1")) == 1
        assert timeline.track_count() == 3
        assert (
            session.observe().project.sequence.main_media_track_id == "track-v1"
        )

        timeline.select_clip("clip-c")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: timeline.track_count() == 0,
            description="deleting the last Clip clears every Track",
            observe=timeline.track_count,
        )
        state = session.observe()
        assert state.project.timeline.tracks == ()
        assert state.project.sequence.main_media_track_id is None
        assert len(timeline.rendered_card_keys()) == 0
        # One history entry for the single delete that cleared the Tracks.
        assert state.editing.history.next_undo is not None

        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="undo restores the cleared Tracks",
            observe=timeline.track_count,
        )
        restored = session.observe().project
        assert [track.id for track in restored.timeline.tracks] == [
            "track-v1",
            "track-v2",
            "track-a1",
        ]
        assert restored.sequence.main_media_track_id == "track-v1"
        assert list(_starts(window, "track-v1")) == ["clip-c"]

        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.track_count() == 0,
            description="redo clears the Tracks again",
            observe=timeline.track_count,
        )
        assert session.observe().project.timeline.tracks == ()
        assert session.observe().project.sequence.main_media_track_id is None
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_end_trim_ripples_downstream(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        pixels_per_second = timeline.pixels_per_second()

        _wait_for_render_ready(workspace, timeline)
        timeline.trim_clip_end("clip-a", -pixels_per_second)
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-b") == _seconds(2),
            description="magnetic end trim ripples downstream",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v1").get("clip-c") == _seconds(6)
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(6)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_reorder_moves_c_before_a(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        pixels_per_second = timeline.pixels_per_second()

        _begin_body_move(
            workspace,
            timeline,
            "clip-c",
            dx=-7 * pixels_per_second,
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-c") == _seconds(0),
            description="magnetic reorder moves C to the front",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        starts = _starts(window, "track-v1")
        assert starts["clip-a"] == _seconds(2)
        assert starts["clip-b"] == _seconds(5)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_media_drop_inserts_at_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()

        media = workspace.media_panel()
        asset_id = media.root.projections[0].asset_id
        clip_b_key = timeline.card_key_for_clip("clip-b")
        clip_b_before = _card_x(timeline, clip_b_key)
        point = timeline.lane_global_point(
            timeline.track_index("track-v1"), _seconds(4)
        )
        media.drag_asset_over(asset_id, (point,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        workspace.wait_for(
            lambda: _card_x(timeline, clip_b_key) > clip_b_before + 1.0,
            description="magnetic preview moves downstream card right",
            observe=lambda: _card_x(timeline, clip_b_key),
            timeout_ms=2_000,
        )
        workspace.release_media_drag_at(point)
        workspace.wait_for(
            lambda: len(
                _session(window)
                .observe()
                .project.timeline.get_track("track-v1")
                .items
            )
            == 4,
            description="magnetic drop inserts one clip",
            timeout_ms=15_000,
            observe=lambda: len(
                _session(window)
                .observe()
                .project.timeline.get_track("track-v1")
                .items
            ),
        )
        starts = _starts(window, "track-v1")
        inserted = next(
            clip_id
            for clip_id in starts
            if clip_id not in {"clip-a", "clip-b", "clip-c"}
        )
        duration = _inserted_duration(window, inserted)
        assert starts["clip-a"] == _seconds(0)
        assert starts[inserted] == _seconds(3)
        assert starts["clip-b"] == _seconds(3) + duration
        assert starts["clip-c"] == _seconds(7) + duration
        assert (
            _starts(window, "track-v2").get("overlay-downstream")
            == _seconds(7)
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_media_drop_creates_one_clip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-126``/ADR-0008: a magnetic main-Track drop lands one composite
    Clip at the snapped boundary and one Undo removes it."""

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        media = workspace.media_panel()
        asset_id = media.root.projections[0].asset_id
        point = timeline.lane_global_point(
            timeline.track_index("track-v1"), _seconds(4)
        )
        media.drag_asset_over(asset_id, (point,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        assert ghost.get("trackKind") == "media"

        workspace.release_media_drag_at(point)
        session = _session(window)
        workspace.wait_for(
            lambda: len(
                session.observe()
                .project.timeline.get_track("track-v1")
                .items
            )
            == 4,
            description="magnetic composite drop committed",
            timeout_ms=15_000,
        )
        state = session.observe()
        assert state.editing.history.entry_count == 1
        # ADR-0008: no companion Track is created.
        assert [track.id for track in state.project.timeline.tracks] == [
            "track-v1",
            "track-v2",
            "track-a1",
        ]
        starts = _starts(window, "track-v1")
        inserted = next(
            clip_id
            for clip_id in starts
            if clip_id not in {"clip-a", "clip-b", "clip-c"}
        )
        duration = _inserted_duration(window, inserted)
        assert starts[inserted] == _seconds(3)
        clip = state.project.timeline.get_clip(inserted)
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
        assert starts["clip-b"] == _seconds(3) + duration
        assert starts["clip-c"] == _seconds(7) + duration

        timeline.click_undo()
        workspace.wait_for(
            lambda: len(
                session.observe()
                .project.timeline.get_track("track-v1")
                .items
            )
            == 3,
            description="undo removes the composite Clip",
            timeout_ms=15_000,
        )
        assert set(_starts(window, "track-v1")) == {
            "clip-a",
            "clip-b",
            "clip-c",
        }
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_media_drop_ignores_unrelated_sync_lane(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Drag insertion changes only its target, including sync-locked lanes."""

    from movix.ui.qt import WorkspaceWindow

    # V1 holds the main content and A1 (sync-locked) holds [6, 9); a 7s
    # main-Track drop snaps to boundary 7, so the sync-locked item crossing 7
    # cannot be displaced and the ghost must report the collision.
    project_file = _make_project_file(tmp_path, straddling_audio=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        media = workspace.media_panel()
        asset_id = media.root.projections[0].asset_id

        point = timeline.lane_global_point(
            timeline.track_index("track-v1"), _seconds(7)
        )
        media.drag_asset_over(asset_id, (point,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        assert ghost.get("blockerCode") is None

        workspace.release_media_drag_at(point)
        workspace.wait_for(
            lambda: _session(window).observe().editing.history.entry_count == 1,
            description="magnetic drop commits without shifting other lanes",
            observe=lambda: _session(window).observe().editing.history,
        )
        assert len(_starts(window, "track-v1")) == 4
        assert _starts(window, "track-a1") == {
            "straddling-audio": _seconds(6),
        }
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_move_out_inserts_and_pushes_target(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        timeline.toggle_magnetic(timeline.track_index("track-v2"))
        session = _session(window)
        pixels_per_second = timeline.pixels_per_second()

        # V2 explicitly enables magnetic editing. Dragging clip-a off the main
        # Track and into V2 resolves to the nearest V2 boundary (7s), previews
        # the displaced overlay, and commits the single final-state plan: the
        # main source compacts and V2's later Clip shifts right by the run.
        _begin_body_move(
            workspace,
            timeline,
            "clip-a",
            target_index=timeline.track_index("track-v2"),
            dx=7 * pixels_per_second,
        )
        clip_key = timeline.card_key_for_clip("clip-a")
        overlay_key = timeline.card_key_for_clip("overlay-downstream")
        scale = timeline.viewport_scale()
        ghost = {
            key: x for key, x, _width in timeline.drag_overlay_geometries()
        }
        assert abs(ghost[clip_key] - 7 * pixels_per_second) <= 1
        # Presentation-only preview: the real pushed card has moved to its
        # final target-Track position before release, not just an overlay.
        _wait_for_card_x(
            workspace,
            timeline,
            overlay_key,
            float(10 * pixels_per_second * scale),
        )
        assert timeline.root._commit_target_track_id == "track-v2"
        assert timeline.root._rejection_visual is None
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("clip-a") == _seconds(7),
            description="clip-a inserts at the V2 boundary",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(10)
        assert _starts(window, "track-v1").get("clip-b") == _seconds(0)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(4)
        assert session.observe().editing.history.entry_count == 1

        window._actions["save"].trigger()
        qt_application.processEvents()
        context = ProjectDocumentContext(
            _flavor(), str(project_file.resolve()).replace("\\", "/")
        )
        persisted = project_from_bytes(
            project_file.read_bytes(),
            source_context=context,
        )
        persisted_v2 = {
            item.id: item.timeline_range.start
            for item in persisted.timeline.get_track("track-v2").items
        }
        assert persisted_v2["clip-a"] == _seconds(7)
        assert persisted_v2["overlay-downstream"] == _seconds(10)

        timeline.click_undo()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-a") == _seconds(0),
            description="undo restores clip-a on V1",
            observe=lambda: _starts(window, "track-v1"),
        )
        assert _starts(window, "track-v2").get("clip-a") is None
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_move_in_inserts_at_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        pixels_per_second = timeline.pixels_per_second()

        main_index = timeline.track_index("track-v1")
        _begin_body_move(
            workspace,
            timeline,
            "overlay-downstream",
            target_index=main_index,
            dx=-4 * pixels_per_second,
        )
        overlay_key = timeline.card_key_for_clip("overlay-downstream")
        ghost = next(
            item
            for item in timeline.drag_overlay_geometries()
            if item[0] == overlay_key
        )
        assert abs(ghost[1] - 3 * pixels_per_second) <= 1
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("overlay-downstream")
            == _seconds(3),
            description="overlay inserts at the main boundary",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v1").get("clip-b") == _seconds(5)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(9)
        # ``TE-REQ-124``: V2 held only the moved Clip, so the same Move
        # transaction removed the emptied source Track.
        assert all(
            track.id != "track-v2"
            for track in session.observe().project.timeline.tracks
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_move_out_clip_keeps_elements(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(
        tmp_path, linked=True, paired_secondary=True
    )
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window,
            qt_application,
            project_file,
            expected_tracks=4,
        )
        timeline = workspace.timeline()
        timeline.toggle_magnetic(timeline.track_index("track-v2"))
        session = _session(window)

        _begin_body_move(
            workspace,
            timeline,
            "linked-video",
            target_index=timeline.track_index("track-v2"),
        )
        # Only the dragged ghost stays an overlay; every V2 Clip the magnetic
        # insert displaces moves its real card to its final position.
        scale = timeline.viewport_scale()
        assert len(timeline.drag_overlay_visual_keys()) == 1
        _wait_for_card_x(
            workspace,
            timeline,
            timeline.card_key_for_clip("overlay-downstream"),
            float(2 * timeline.pixels_per_second() * scale),
        )
        _wait_for_card_x(
            workspace,
            timeline,
            timeline.card_key_for_clip("secondary-video"),
            float(4 * timeline.pixels_per_second() * scale),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("linked-video")
            == _seconds(0),
            description="composite Clip lands on V2",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        # ADR-0008: the whole composite Clip (Video + Audio Elements) moves as
        # one card; V2's magnetic insert pushes its later content right.
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(2)
        assert _starts(window, "track-v2").get("secondary-video") == _seconds(4)
        assert _starts(window, "track-v1").get("clip-b") == _seconds(1)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(5)
        project = session.observe().project
        clip = project.timeline.get_clip("linked-video")
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_linked_pair_round_trip_restores_main_pair(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A pointer move V1/A1 -> V2/A2 -> V1/A1 remains one linked card."""

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(
        tmp_path,
        linked=True,
        paired_secondary=True,
        paired_main_tail=True,
    )
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window,
            qt_application,
            project_file,
            expected_tracks=4,
        )
        timeline = workspace.timeline()
        timeline.toggle_magnetic(timeline.track_index("track-v2"))
        session = _session(window)

        _begin_body_move(
            workspace,
            timeline,
            "linked-video",
            target_index=timeline.track_index("track-v2"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("linked-video")
            == _seconds(0),
            description="composite Clip lands on V2",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v1").get("main-tail-video") == _seconds(1)

        _begin_body_move(
            workspace,
            timeline,
            "linked-video",
            target_index=timeline.track_index("track-v1"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("linked-video")
            == _seconds(0),
            description="composite Clip returns to V1",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v1").get("main-tail-video") == _seconds(2)
        assert _starts(window, "track-v2").get("secondary-video") == _seconds(2)
        assert session.observe().editing.history.entry_count == 2
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_move_out_clip_never_drops_audio(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, linked=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)

        _begin_body_move(
            workspace,
            timeline,
            "linked-video",
            target_index=timeline.track_index("track-v2"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("linked-video")
            == _seconds(0),
            description="composite Clip moves with its Audio Element",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        assert session.observe().editing.history.entry_count == 1
        clip = session.observe().project.timeline.get_clip("linked-video")
        # ADR-0008: the Video and Audio Elements are one Clip, so a cross-Track
        # Move can never leave the Audio behind.
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_cross_track_mixed_selection_rejected(
    qt_application: object,
    tmp_path: Path,
    fails_on_slot_exception: None,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)

        timeline.toggle_clip_selection("overlay-downstream")
        timeline.toggle_clip_selection("clip-b")
        assert set(timeline.root._selected_clip_ids) == {
            "clip-b",
            "overlay-downstream",
        }
        entry_count = session.observe().editing.history.entry_count
        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-v2"),
        )
        timeline.release_drag_pointer()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == entry_count
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
        # ``TE-REQ-107``: the mixed selection is a typed magnetic refusal, not
        # an exception swallowed by the Qt slot boundary.
        assert timeline.root._rejection_visual is not None
        assert timeline.root._rejection_visual["code"] == (
            "selection_not_on_main_track"
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_off_cross_track_stays_exact(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()

        # Turn magnetic off on the main Track; V2 defaults to off, so
        # the gesture is a plain exact Move: no source compaction, no target
        # insert/push, and a collision would be a structured refusal.
        timeline.toggle_magnetic(timeline.track_index("track-v1"))
        workspace.wait_for(
            lambda: timeline.magnetic_enabled() is False,
            description="main-track magnetic toggle turns off",
            observe=timeline.magnetic_enabled,
        )
        assert timeline.magnetic_button_active(
            timeline.track_index("track-v2")
        ) is False
        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-v2"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("clip-b") == _seconds(3),
            description="clip-b lands exactly on V2 with magnetic off",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        # Magnetic off keeps the main Track gap untouched.
        assert _starts(window, "track-v1").get("clip-c") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_cross_track_escape_cancel_has_no_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        timeline.toggle_magnetic(timeline.track_index("track-v2"))
        session = _session(window)
        entry_count = session.observe().editing.history.entry_count
        pushed_key = timeline.card_key_for_clip("overlay-downstream")
        pushed_before = _card_x(timeline, pushed_key)

        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-v2"),
        )
        # The give-way preview is live during the drag...
        workspace.wait_for(
            lambda: _card_x(timeline, pushed_key) != pushed_before,
            description="target card to preview its give-way position",
            observe=lambda: _card_x(timeline, pushed_key),
        )
        timeline.cancel_drag_with_escape()
        assert timeline.root.has_active_drag is False
        # ...and Escape restores the card without touching the Project. The
        # give-way preview is presentation-only state that is dropped on the
        # next projection publish, not inside the Escape handler, so the final
        # geometry is observed with the same bounded wait the other give-way
        # assertions use instead of reading a mid-animation value.
        _wait_for_card_x(
            workspace, timeline, pushed_key, pushed_before
        )
        assert _card_x(timeline, pushed_key) == pytest.approx(
            pushed_before, abs=1e-6
        )
        assert session.observe().editing.history.entry_count == entry_count
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_cross_track_locked_participant_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, extra_video_track=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window,
            qt_application,
            project_file,
            expected_tracks=4,
        )
        timeline = workspace.timeline()
        session = _session(window)

        # An unrelated locked V2 is not a move-out participant. The Move to V3
        # must still commit and leave V2's content exactly where it was.
        timeline.toggle_track_lock(timeline.track_index("track-v2"))
        workspace.wait_for(
            lambda: _session(window)
            .observe()
            .project.timeline.get_track("track-v2")
            .locked
            is True,
            description="V2 to become locked",
            observe=lambda: _session(window)
            .observe()
            .project.timeline.get_track("track-v2")
            .locked,
        )
        entry_count = session.observe().editing.history.entry_count
        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-v3"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v3").get("clip-b")
            == _seconds(3),
            description="unrelated locked Track does not block move-out",
            observe=lambda: _starts(window, "track-v3"),
        )
        assert session.observe().editing.history.entry_count == entry_count + 1
        assert _starts(window, "track-v1").get("clip-b") is None
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_cross_track_stale_release_is_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.editing import (
        ProjectEditRequest,
    )
    from movix.editing.project_edits import ReplaceProgramSettingsEdit
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)

        _begin_body_move(
            workspace,
            timeline,
            "clip-a",
            target_index=timeline.track_index("track-v2"),
        )
        observation = session.observe()
        session.editing.execute(
            ProjectEditRequest(
                expected=observation.editing.version,
                operations=(
                    ReplaceProgramSettingsEdit(
                        ProgramSettings(
                            FrameRate(25, 1),
                            ProgramCanvas(1280, 720, Fraction(1, 1)),
                        )
                    ),
                ),
                name="Competing edit",
            )
        )
        # The stale release must not add a second entry or mutate the Timeline.
        timeline.release_drag_pointer()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == 1
        assert _starts(window, "track-v1").get("clip-a") == _seconds(0)
        assert _starts(window, "track-v2").get("clip-a") is None
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_incompatible_target_rejection_is_structured(
    qt_application: object,
    tmp_path: Path,
    fails_on_slot_exception: None,
) -> None:
    """Dragging a main Video Clip onto an Audio Track is a typed refusal.

    The magnetic planner refuses the incompatible target, so the release must
    report the structured reason with zero side effects instead of raising an
    exception inside the commit slot.
    """

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, caption_track=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window,
            qt_application,
            project_file,
            expected_tracks=4,
        )
        timeline = workspace.timeline()
        session = _session(window)
        before = session.observe()

        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-s1"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: timeline.root.has_active_drag is False
            and timeline.root._rejection_visual is not None,
            description="magnetic refusal feedback",
            observe=lambda: timeline.root._rejection_visual,
        )
        assert timeline.root._rejection_visual["code"] == (
            "move_target_incompatible"
        )
        after = session.observe()
        assert (
            after.editing.history.entry_count
            == before.editing.history.entry_count
        )
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is before.state.is_dirty
        assert _starts(window, "track-v1")["clip-b"] == _seconds(3)
        assert _starts(window, "track-s1") == {}
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_identity_reorder_is_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
    fails_on_slot_exception: None,
) -> None:
    """A magnetic reorder that lands on the same boundary is a real ``NO_OP``.

    The app planner keeps the identity move so the editing transaction owner
    reports ``NO_OP`` with a real transaction id; the drag must create no
    history and must not raise inside the commit slot.
    """

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        before = session.observe()
        pixels_per_second = timeline.pixels_per_second()

        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            dx=4 * pixels_per_second,
        )
        # The drag proposes the Clip's own end boundary; the planner maps it
        # back to the run start, so the release is an identity move.
        assert timeline.root._commit_target_track_id == "track-v1"
        assert timeline.root._rejection_visual is None
        placement = timeline.move_placement_previews()
        assert len(placement) == 1
        assert float(placement[0]["x"]) == pytest.approx(
            3 * pixels_per_second, abs=1
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="identity drag to finish",
        )
        assert timeline.root.last_move_intent is not None
        after = session.observe()
        assert (
            after.editing.history.entry_count
            == before.editing.history.entry_count
        )
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert timeline.root._rejection_visual is None
        assert _starts(window, "track-v1")["clip-b"] == _seconds(3)
        assert _starts(window, "track-v1")["clip-c"] == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_move_in_keeps_source_track_with_remaining_clip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-104``/``TE-REQ-124``: a source Track with content survives.

    Moving the earlier of two Clips from a secondary Video Track into the main
    Track leaves the later Clip behind. The source Track is kept because it
    still holds a Clip; that Clip keeps its absolute time even with sync lock.
    """

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, secondary_pair=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        timeline.toggle_magnetic(timeline.track_index("track-v2"))
        session = _session(window)

        _begin_body_move(
            workspace,
            timeline,
            "secondary-head",
            target_index=timeline.track_index("track-v1"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("secondary-head")
            == _seconds(3),
            description="secondary-head inserts at the main boundary",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v1")["clip-b"] == _seconds(7)
        assert _starts(window, "track-v1")["clip-c"] == _seconds(11)
        assert _starts(window, "track-v2")["overlay-downstream"] == _seconds(3)
        track_ids = {
            track.id for track in session.observe().project.timeline.tracks
        }
        assert "track-v2" in track_ids
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_second_drag_after_success_clears_feedback_and_undo_redo(
    qt_application: object,
    tmp_path: Path,
    fails_on_slot_exception: None,
) -> None:
    """A refused gesture must not block the next one or leave stale feedback.

    After a successful cross-Track move the Clip stays draggable: an
    incompatible target shows structured feedback, the next press clears it, and
    a following legal move commits. Each successful gesture is its own history
    entry with exact Undo/Redo.
    """

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(
        tmp_path, extra_video_track=True, caption_track=True
    )
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window, qt_application, project_file, expected_tracks=5
        )
        timeline = workspace.timeline()
        session = _session(window)

        # Gesture 1: move the overlay out of V2 into the main Track. V2 empties
        # and is removed by the same transaction.
        _begin_body_move(
            workspace,
            timeline,
            "overlay-downstream",
            target_index=timeline.track_index("track-v1"),
            dx=-4 * timeline.pixels_per_second(),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("overlay-downstream")
            == _seconds(3),
            description="overlay lands on the main Track",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        assert all(
            track.id != "track-v2"
            for track in session.observe().project.timeline.tracks
        )
        assert session.observe().editing.history.entry_count == 1

        # The Caption lane sits below the video and audio bands, so it must be
        # scrolled into view before it can be pointed at (``TE-REQ-156`` added
        # the reserved band above the video band, which pushed the stack down).
        if timeline.vertical_scrollbar_active():
            timeline.drag_vertical_scrollbar(10_000.0)
            workspace.process_events()

        # Gesture 2: an incompatible target is refused with visible feedback.
        _begin_body_move(
            workspace,
            timeline,
            "overlay-downstream",
            target_index=timeline.track_index("track-s1"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: timeline.root.has_active_drag is False
            and timeline.root._rejection_visual is not None,
            description="refusal feedback after the second gesture",
            observe=lambda: timeline.root._rejection_visual,
        )
        assert timeline.root._rejection_visual["code"] == (
            "move_target_incompatible"
        )
        assert session.observe().editing.history.entry_count == 1

        # The next press starts a fresh gesture and clears the stale feedback.
        _begin_body_move(
            workspace,
            timeline,
            "overlay-downstream",
            target_index=timeline.track_index("track-v3"),
            dx=-2 * timeline.pixels_per_second(),
        )
        assert timeline.root._rejection_visual is None
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v3").get("overlay-downstream")
            == _seconds(1),
            description="overlay lands on V3",
            observe=lambda: _starts(window, "track-v3"),
            timeout_ms=15_000,
        )
        assert session.observe().editing.history.entry_count == 2

        # Undo both gestures exactly, then Redo both.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("overlay-downstream")
            == _seconds(3),
            description="first Undo restores the main-Track placement",
            observe=lambda: _starts(window, "track-v1"),
        )
        assert _starts(window, "track-v3") == {}
        timeline.click_undo()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("overlay-downstream")
            == _seconds(7),
            description="second Undo restores the source Track and Clip",
            observe=lambda: _starts(window, "track-v2"),
        )
        assert "track-v2" in {
            track.id for track in session.observe().project.timeline.tracks
        }
        assert session.observe().editing.history.entry_count == 2
        assert session.observe().editing.history.cursor == 0

        timeline.click_redo()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("overlay-downstream")
            == _seconds(3),
            description="first Redo replays the move into the main Track",
            observe=lambda: _starts(window, "track-v1"),
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _starts(window, "track-v3").get("overlay-downstream")
            == _seconds(1),
            description="second Redo replays the move to V3",
            observe=lambda: _starts(window, "track-v3"),
        )
        assert session.observe().editing.history.cursor == 2
    finally:
        _dispose(window, qt_application)


def test_semantic_per_track_magnetic_toggles_are_independent(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        v1_index = timeline.track_index("track-v1")
        v2_index = timeline.track_index("track-v2")
        revision = session.observe().state.project_revision
        entries = session.observe().editing.history.entry_count

        assert timeline.magnetic_button_active(v1_index) is True
        assert timeline.magnetic_button_active(v2_index) is False
        timeline.toggle_magnetic(v2_index)
        workspace.wait_for(
            lambda: timeline.magnetic_button_active(v2_index) is True,
            description="V2 magnetic switch turns on",
            observe=lambda: timeline.magnetic_button_active(v2_index),
        )
        # The main Track's switch is independent and untouched.
        assert timeline.magnetic_button_active(v1_index) is True
        assert timeline.magnetic_enabled() is True
        # Session-only: never a Project edit, dirty or revision change.
        assert session.observe().state.project_revision == revision
        assert session.observe().editing.history.entry_count == entries

        timeline.toggle_magnetic(v2_index)
        workspace.wait_for(
            lambda: timeline.magnetic_button_active(v2_index) is False,
            description="V2 magnetic switch turns back off",
            observe=lambda: timeline.magnetic_button_active(v2_index),
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_secondary_track_magnetic_reorder(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, secondary_pair=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        timeline.toggle_magnetic(timeline.track_index("track-v2"))
        pixels_per_second = timeline.pixels_per_second()

        # V2 owns secondary-head (3-7) and overlay-downstream (7-9). A magnetic
        # reorder inside the secondary Track compacts the source and reinserts.
        _begin_body_move(
            workspace,
            timeline,
            "overlay-downstream",
            target_index=timeline.track_index("track-v2"),
            dx=-4 * pixels_per_second,
        )
        # The secondary magnetic insert really gives way during the drag: the
        # pushed sibling card already sits at its final V2 position.
        _wait_for_card_x(
            workspace,
            timeline,
            timeline.card_key_for_clip("secondary-head"),
            float(5 * pixels_per_second * timeline.viewport_scale()),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("overlay-downstream")
            == _seconds(3),
            description="overlay reorders to the front of V2",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v2").get("secondary-head") == _seconds(5)
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("finish", ["release", "escape"])
@pytest.mark.parametrize(
    (
        "target_track", "clip_id", "original_seconds", "pointer_delta",
        "final_seconds",
    ),
    [
        ("track-v1", "clip-c", 7, -6, 0),
        ("track-v2", "clip-a", 0, 6, 7),
    ],
)
def test_move_follows_pointer_with_separate_final_placement(
    qt_application: object,
    tmp_path: Path,
    finish: str,
    target_track: str,
    clip_id: str,
    original_seconds: int,
    pointer_delta: int,
    final_seconds: int,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace = _open(
            window, qt_application,
            _make_project_file(tmp_path, overlay=target_track != "track-v1"),
        )
        timeline = workspace.timeline()
        if target_track != "track-v1":
            timeline.toggle_magnetic(timeline.track_index(target_track))
        session = _session(window)
        before = session.observe()
        pixels = timeline.pixels_per_second()
        key = timeline.card_key_for_clip(clip_id)
        _begin_body_move(
            workspace, timeline, clip_id,
            target_index=timeline.track_index(target_track),
            dx=pointer_delta * pixels,
        )
        ghost = timeline.drag_overlay_geometry(key)
        assert float(ghost.x) == pytest.approx(
            (original_seconds + pointer_delta) * pixels, abs=1
        )
        preview = timeline.move_placement_previews()
        assert len(preview) == 1, timeline.root._rejection_visual
        assert preview[0]["visualKey"] == key
        assert preview[0]["x"] == pytest.approx(final_seconds * pixels)
        assert preview[0]["newTrack"] is False

        # Within the same magnetic slot, both axes of the held card remain
        # continuous while the separate final placement stays at the seam.
        timeline.move_drag_pointer(dx=pixels / 2, dy=5)
        moved = timeline.drag_overlay_geometry(key)
        assert float(moved.x - ghost.x) == pytest.approx(pixels / 2, abs=1)
        assert float(moved.y - ghost.y) == pytest.approx(5, abs=1)
        assert timeline.move_placement_previews() == preview
        during = session.observe()
        assert during.state.project_revision == before.state.project_revision
        assert during.state.is_dirty == before.state.is_dirty
        assert during.editing.history.entry_count == (
            before.editing.history.entry_count
        )

        if finish == "escape":
            timeline.cancel_drag_with_escape()
            assert _starts(window, "track-v1")[clip_id] == (
                _seconds(original_seconds)
            )
            assert session.observe().editing.history.entry_count == 0
        else:
            timeline.release_drag_pointer()
            workspace.wait_for(
                lambda: _starts(window, target_track).get(clip_id)
                == _seconds(final_seconds),
                description="release commits the placement frame",
            )
            assert session.observe().editing.history.entry_count == 1
            timeline.click_undo()
            workspace.wait_for(
                lambda: _starts(window, "track-v1").get(clip_id)
                == _seconds(original_seconds),
                description="undo restores the freely dragged Clip",
            )
        assert timeline.move_placement_previews() == ()
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_target_magnetic_off_collision_is_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        v2_index = timeline.track_index("track-v2")
        assert timeline.magnetic_button_active(v2_index) is False

        # V2 magnetic off keeps a plain exact Move, so an occupied drop time is
        # a structured collision refusal with zero side effects.
        _begin_body_move(
            workspace,
            timeline,
            "clip-a",
            target_index=v2_index,
            dx=7 * timeline.pixels_per_second(),
        )
        assert timeline.root._commit_target_track_id is None
        assert timeline.root._rejection_visual is not None
        assert timeline.root._rejection_visual["code"] == "clip_overlap"
        # Magnetic off never previews give-way: the target card stays put.
        assert _card_x(
            timeline, timeline.card_key_for_clip("overlay-downstream")
        ) == pytest.approx(
            float(7 * timeline.pixels_per_second() * timeline.viewport_scale())
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="rejected exact move finishes",
        )
        assert _starts(window, "track-v2").get("clip-a") is None
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
        assert _starts(window, "track-v1").get("clip-a") == _seconds(0)
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_semantic_main_drag_out_keeps_source_layout_until_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        timeline.toggle_magnetic(timeline.track_index("track-v2"))
        session = _session(window)
        pixels_per_second = timeline.pixels_per_second()

        # Two-phase feedback exception: dragging off the main Track shows the
        # target insert/push preview, but never a source-Track compaction
        # preview. The source compacts only in the commit transaction.
        source_before = {
            clip_id: _card_x(timeline, timeline.card_key_for_clip(clip_id))
            for clip_id in ("clip-b", "clip-c")
        }
        _begin_body_move(
            workspace,
            timeline,
            "clip-a",
            target_index=timeline.track_index("track-v2"),
            dx=7 * pixels_per_second,
        )
        # The target Track really gives way: the pushed V2 card moves to its
        # final position, while the main source Track never previews compaction.
        _wait_for_card_x(
            workspace,
            timeline,
            timeline.card_key_for_clip("overlay-downstream"),
            float(10 * pixels_per_second * timeline.viewport_scale()),
        )
        for clip_id, before_x in source_before.items():
            assert _card_x(
                timeline, timeline.card_key_for_clip(clip_id)
            ) == pytest.approx(before_x)
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("clip-a") == _seconds(7),
            description="clip-a inserts into V2",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        # Only after release does the main source compact.
        assert _starts(window, "track-v1").get("clip-b") == _seconds(0)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(4)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_toggle_resets_on_save_close_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A per-Track magnetic switch is session-only across Save/Close/Reopen.

    Opening a multi-MEDIA-Track project and switching on one secondary Track's
    magnetic preference must not touch Project truth, history, dirty or
    revision. After Save, a real tab close and reopening the same file, the
    switch is back to the default off while every other project value is
    unchanged.
    """

    from movix.core import create_project_semantic_snapshot
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, secondary_pair=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        v1_index = timeline.track_index("track-v1")
        v2_index = timeline.track_index("track-v2")
        before = session.observe()
        before_project = create_project_semantic_snapshot(before.project)
        before_revision = before.state.project_revision
        before_dirty = before.state.is_dirty
        before_entries = before.editing.history.entry_count
        assert timeline.magnetic_button_active(v2_index) is False

        # 1. Open a project with several MEDIA Tracks and switch one secondary
        # Track's magnetic preference on through the real track-header button.
        timeline.toggle_magnetic(v2_index)
        workspace.wait_for(
            lambda: timeline.magnetic_button_active(v2_index) is True,
            description="V2 magnetic switch turns on",
            observe=lambda: timeline.magnetic_button_active(v2_index),
        )

        # 2. The switch is session-only: Project/history/dirty/revision are
        # untouched, and a sibling MEDIA Track keeps its own preference.
        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == before_project
        assert after.state.project_revision == before_revision
        assert after.state.is_dirty is before_dirty
        assert after.editing.history.entry_count == before_entries
        assert timeline.magnetic_button_active(v1_index) is True

        # 3. Save, then close the tab through the real close control and reopen
        # the same project file.
        window._actions["save"].trigger()
        workspace.process_events()
        saved_project = create_project_semantic_snapshot(
            session.observe().project
        )
        workspace.close_tab(0)
        workspace.process_events()

        reopened = window.open_project(project_file)
        assert reopened is not None and reopened.status.value == "committed"
        window.show()
        qt_application.processEvents()
        reopened_workspace = WorkspaceDriver(
            window, application=qt_application
        )
        reopened_timeline = reopened_workspace.timeline()
        reopened_workspace.wait_for(
            lambda: reopened_timeline.track_count() == 3,
            description="reopened MEDIA Tracks render",
            observe=reopened_timeline.track_count,
        )
        reopened_session = _session(window)

        # 4. The switch is back to the default off and the Project content is
        # identical to the saved file.
        assert reopened_timeline.magnetic_button_active(
            reopened_timeline.track_index("track-v2")
        ) is False
        assert create_project_semantic_snapshot(
            reopened_session.observe().project
        ) == saved_project
    finally:
        _dispose(window, qt_application)
