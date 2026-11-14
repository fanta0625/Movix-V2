"""Semantic UI driver tests for persistent Track Lock / Sync Lock controls.

Migrated to the v0.5 composite model (ADR-0008): every Track is a real
``MEDIA`` or ``SUBTITLE`` Track holding composite Clips, and every Clip is one
visible card. There is no ``AVClipLink`` companion Track and no hidden Audio
lane, so the old companion-header oracle is gone.

Covered ``TE-REQ`` set: persistent Lock/Sync Lock toggle with Undo/Redo and
Save/Reopen, structured Lock rejection for Move, Trim, Split, Delete and Detach
with zero side effects, Sync-Lock participation limited to the established
Ripple/Insert/Magnetic participants, a locked secondary Track that rejects only
when it actually has content to move, audio-only composite Clips on their own
``MEDIA`` Track, multi-Track control independence and per-tab isolation.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.app import (  # noqa: E402
    CommandId,
    SaveWorkspaceProjectRequest,
    WorkspaceCommandInvocation,
)
from movix.core import (  # noqa: E402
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
from movix.core._clip import (  # noqa: E402
    AudioElement,
    Clip,
    ClipCompositing,
    VideoElement,
)
from movix.core import Project  # noqa: E402
from movix.core._project_codec import (  # noqa: E402
    project_to_bytes,
)

_EDIT_RATE = FrameRate(25)
_PIXELS_PER_SECOND = 100


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _base_project(name: str, path: Path) -> Project:
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    return project


def _write(path: Path, project: Project) -> Path:
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _local(duration: Time) -> TimeRange:
    return TimeRange(Time.zero(), duration)


def _av_clip(
    clip_id: str,
    *,
    start: Time,
    duration: Time = Time.seconds(2),
) -> Clip:
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, duration),
        elements=(
            VideoElement(
                f"{clip_id}-video",
                "asset-1",
                "video-0",
                _local(duration),
                _local(duration),
            ),
            AudioElement(
                f"{clip_id}-audio",
                "asset-1",
                "audio-0",
                _local(duration),
                _local(duration),
            ),
        ),
        primary_element_id=f"{clip_id}-video",
        compositing=ClipCompositing(),
    )


def _audio_only_clip(
    clip_id: str,
    *,
    start: Time,
    duration: Time = Time.seconds(2),
) -> Clip:
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, duration),
        elements=(
            AudioElement(
                f"{clip_id}-audio",
                "asset-1",
                "audio-0",
                _local(duration),
                _local(duration),
            ),
        ),
        primary_element_id=f"{clip_id}-audio",
    )


def _video_only_clip(
    clip_id: str,
    *,
    start: Time,
    duration: Time = Time.seconds(2),
) -> Clip:
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, duration),
        elements=(
            VideoElement(
                f"{clip_id}-video",
                "asset-1",
                "video-0",
                _local(duration),
                _local(duration),
            ),
        ),
        primary_element_id=f"{clip_id}-video",
        compositing=ClipCompositing(),
    )


def _add_media_track(
    project: Project,
    track_id: str,
    name: str,
    *,
    locked: bool = False,
    sync_locked: bool = True,
) -> None:
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id=track_id,
        name=name,
        kind=TrackKind.MEDIA,
        sync_locked=sync_locked,
    )
    if locked:
        editor.set_track_locked(track_id, True)


def _basic_lock_project(path: Path) -> Path:
    """M1 has one composite Clip; M2 is an empty sync-locked MEDIA Track."""

    project = _base_project("Track Lock", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    editor.add_track(track_id="track-m2", name="M2", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "track-m1",
        _av_clip("clip-1", start=Time.seconds(1)),
    )
    return _write(path, project)


def _ripple_lock_project(
    path: Path,
    *,
    secondary_start: Time | None,
    secondary_locked: bool = False,
    secondary_sync_locked: bool = True,
) -> Path:
    """M1 clip-1 [1s,3s); optional M2 downstream clip for Ripple participation."""

    project = _base_project("Ripple Lock", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="track-m1",
        name="M1",
        kind=TrackKind.MEDIA,
        sync_locked=True,
    )
    editor.set_main_media_track("track-m1")
    editor.add_track(
        track_id="track-m2",
        name="M2",
        kind=TrackKind.MEDIA,
        sync_locked=secondary_sync_locked,
    )
    editor.insert_clip("track-m1", _av_clip("clip-1", start=Time.seconds(1)))
    if secondary_start is not None:
        editor.insert_clip(
            "track-m2",
            _video_only_clip("clip-2", start=secondary_start),
        )
    if secondary_locked:
        editor.set_track_locked("track-m2", True)
    return _write(path, project)


def _audio_only_project(path: Path) -> Path:
    """An audio-only composite Clip owns its own independent MEDIA Track."""

    project = _base_project("Audio Only", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    editor.insert_clip(
        "track-m1",
        _audio_only_clip("clip-a", start=Time.seconds(1)),
    )
    return _write(path, project)


def _multi_track_project(path: Path) -> Path:
    project = _base_project("Multi Track", path)
    editor = project.edit_timeline(project.timeline.id)
    for index in (1, 2, 3):
        editor.add_track(
            track_id=f"track-m{index}",
            name=f"M{index}",
            kind=TrackKind.MEDIA,
        )
    editor.set_main_media_track("track-m1")
    for index in (1, 2, 3):
        editor.insert_clip(
            f"track-m{index}",
            _video_only_clip(
                f"clip-{index}",
                start=Time.seconds(index),
            ),
        )
    return _write(path, project)


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _track(session: object, track_id: str) -> object:
    return session.observe().project.timeline.get_track(track_id)


def _track_ids(session: object) -> tuple[str, ...]:
    return tuple(
        track.id for track in session.observe().project.timeline.tracks
    )


def _item(session: object, clip_id: str):
    return session.observe().project.timeline.get_clip(clip_id)


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1, 1):
        timeline.root._propose_horizontal_scale(Fraction(1, 1))
        workspace.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale
            == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_track_lock_toggle_persists_with_undo_redo_and_accessible_state(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _basic_lock_project(tmp_path / "track_lock.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="initial 2 tracks rendered",
            observe=timeline.track_count,
        )
        initial_revision = session.observe().state.project_revision
        assert _track(session, "track-m1").locked is False
        assert _track(session, "track-m1").sync_locked is True
        assert timeline.track_lock_active(0) is False
        assert timeline.track_sync_lock_active(0) is True
        assert timeline.track_lock_accessible_name(0) == "Lock track"
        assert timeline.track_sync_lock_accessible_name(0) == (
            "Disable track sync lock"
        )
        assert "Unlocked" in timeline.track_lock_tooltip(0)
        assert "Insert/ripple" in timeline.track_sync_lock_tooltip(0)

        # 1. Explicit lock toggle is one persistent Project transaction.
        timeline.toggle_track_lock(timeline.track_index("track-m1"))
        workspace.wait_for(
            lambda: _track(session, "track-m1").locked is True,
            description="track M1 to become locked",
            observe=lambda: _track(session, "track-m1").locked,
        )
        state = session.observe()
        assert state.state.is_dirty is True
        assert state.state.project_revision == initial_revision + 1
        assert state.editing.history.entry_count == 1
        assert state.editing.history.cursor == 1
        assert timeline.track_lock_active(0) is True
        assert timeline.track_lock_accessible_name(0) == "Unlock track"
        assert "Locked" in timeline.track_lock_tooltip(0)
        assert "locked" in window.statusBar().currentMessage().lower()

        # 2. Undo/Redo restore the exact persisted state.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _track(session, "track-m1").locked is False,
            description="track M1 to become unlocked after undo",
            observe=lambda: _track(session, "track-m1").locked,
        )
        assert session.observe().state.is_dirty is False
        assert timeline.track_lock_active(0) is False

        timeline.click_redo()
        workspace.wait_for(
            lambda: _track(session, "track-m1").locked is True,
            description="track M1 to become locked after redo",
            observe=lambda: _track(session, "track-m1").locked,
        )
        assert session.observe().state.is_dirty is True

        # 3. Sync Lock is an independent persistent toggle and never fabricates
        #    content movement by itself.
        cursor_before = session.observe().editing.history.cursor
        timeline.toggle_track_sync_lock(1)
        workspace.wait_for(
            lambda: _track(session, "track-m2").sync_locked is False,
            description="track M2 sync lock to become disabled",
            observe=lambda: _track(session, "track-m2").sync_locked,
        )
        assert _track(session, "track-m1").locked is True
        assert session.observe().editing.history.cursor == cursor_before + 1
        assert timeline.track_sync_lock_active(1) is False
        assert timeline.track_sync_lock_accessible_name(1) == (
            "Enable track sync lock"
        )
        assert "Disabled" in timeline.track_sync_lock_tooltip(1)
        assert _track(session, "track-m2").items == ()

        # 4. Save/Reopen keeps both persisted flags.
        router = window._command_router
        target = router.snapshot().current_target
        assert target is not None
        save = router.dispatch(
            WorkspaceCommandInvocation(
                f"save-{uuid4().hex}",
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

        reopened_window = WorkspaceWindow()
        try:
            assert reopened_window.open_project(path) is not None
            reopened_window.resize(1_920, 1_080)
            reopened_window.show()
            qt_application.processEvents()
            reopened = _current_session(reopened_window).observe().project
            assert reopened.timeline.get_track("track-m1").locked is True
            assert reopened.timeline.get_track("track-m2").sync_locked is False
        finally:
            reopened_window.close()
    finally:
        _dispose(window, qt_application)


def test_track_lock_blocks_move_trim_split_delete_and_detach(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _basic_lock_project(tmp_path / "lock_block.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.toggle_track_lock(timeline.track_index("track-m1"))
        workspace.wait_for(
            lambda: _track(session, "track-m1").locked is True,
            description="track M1 to become locked",
            observe=lambda: _track(session, "track-m1").locked,
        )
        baseline = session.observe()
        baseline_entries = baseline.editing.history.entry_count
        baseline_revision = baseline.state.project_revision
        baseline_range = _item(session, "clip-1").timeline_range
        timeline.select_clip("clip-1")
        selection_before = timeline.root._selected_clip_ids

        def assert_unchanged() -> None:
            state = session.observe()
            assert state.editing.history.entry_count == baseline_entries
            assert state.state.project_revision == baseline_revision
            assert _item(session, "clip-1").timeline_range == baseline_range
            assert timeline.root._selected_clip_ids == selection_before

        # Move: the locked card never starts a committing body drag.
        timeline.press_clip_body("clip-1")
        if timeline.pointer_mode() == "move":
            timeline.move_drag_pointer(dx=80)
            timeline.release_drag_pointer()
        workspace.process_events()
        assert_unchanged()

        # Trim: a locked edge refuses the commit.
        timeline.trim_clip_end("clip-1", -_PIXELS_PER_SECOND)
        workspace.process_events()
        assert_unchanged()

        # Split: the Blade tool refuses a locked card target.
        timeline.select_clip("clip-1")
        timeline.press_clip_frame("clip-1")
        timeline.release_clip_frame("clip-1")
        workspace.process_events()
        assert len(session.observe().project.timeline.get_track("track-m1").items) == 1
        assert_unchanged()

        # Delete: rejected atomically.
        timeline.select_clip("clip-1")
        timeline.press_delete_key()
        workspace.process_events()
        assert "locked" in window.statusBar().currentMessage().lower()
        assert_unchanged()

        # Detach: disabled command and a clicked menu item both reject.
        assert window._actions["detach"].isEnabled() is False
        timeline.request_clip_detach_menu("clip-1")
        timeline.click_clip_detach_action("timelineDetachElement-clip-1-audio")
        workspace.process_events()
        assert_unchanged()
        assert len(_item(session, "clip-1").elements) == 2
    finally:
        _dispose(window, qt_application)


def test_locked_empty_track_removal_is_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _basic_lock_project(tmp_path / "lock_remove.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.toggle_track_lock(1)
        workspace.wait_for(
            lambda: _track(session, "track-m2").locked is True,
            description="track M2 to become locked",
            observe=lambda: _track(session, "track-m2").locked,
        )
        entries = session.observe().editing.history.entry_count
        timeline.delete_track(1)
        qt_application.processEvents()
        assert timeline.track_count() == 2
        assert session.observe().editing.history.entry_count == entries
        assert _track(session, "track-m2") is not None

        # Unlocking restores the ordinary Track removal entry point.
        timeline.toggle_track_lock(1)
        workspace.wait_for(
            lambda: _track(session, "track-m2").locked is False,
            description="track M2 to become unlocked",
            observe=lambda: _track(session, "track-m2").locked,
        )
        timeline.delete_track(1)
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.tracks) == 1,
            description="empty M2 to be removed once unlocked",
            observe=lambda: len(session.observe().project.timeline.tracks),
        )
    finally:
        _dispose(window, qt_application)


def test_sync_locked_secondary_participates_only_when_it_must_move(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    # Case A: unlocked sync-locked secondary shifts downstream with Ripple.
    path_a = _ripple_lock_project(
        tmp_path / "ripple_unlocked.movix",
        secondary_start=Time.seconds(4),
    )
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path_a)
        timeline.ripple_trim_clip_end("clip-1", -_PIXELS_PER_SECOND)
        workspace.wait_for(
            lambda: _item(session, "clip-2").timeline_range.start
            == Time.seconds(3),
            description="sync-locked secondary to ripple downstream",
            observe=lambda: _item(session, "clip-2").timeline_range,
        )
        assert _item(session, "clip-1").timeline_range.duration == Time.seconds(1)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)

    # Case B: locked secondary with content to move rejects the whole edit.
    path_b = _ripple_lock_project(
        tmp_path / "ripple_locked_dirty.movix",
        secondary_start=Time.seconds(4),
        secondary_locked=True,
    )
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path_b)
        before = session.observe()
        timeline.ripple_trim_clip_end("clip-1", -_PIXELS_PER_SECOND)
        workspace.process_events()
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert _item(session, "clip-1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert _item(session, "clip-2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
    finally:
        _dispose(window, qt_application)

    # Case C: locked secondary whose content lies before the ripple boundary is
    # allowed, because it would not move.
    path_c = _ripple_lock_project(
        tmp_path / "ripple_locked_clean.movix",
        secondary_start=None,
        secondary_locked=True,
    )
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path_c)
        timeline.ripple_trim_clip_end("clip-1", -_PIXELS_PER_SECOND)
        workspace.wait_for(
            lambda: _item(session, "clip-1").timeline_range.duration
            == Time.seconds(1),
            description="locked clean secondary to allow Ripple",
            observe=lambda: _item(session, "clip-1").timeline_range,
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)

    # Case D: a sync_locked=False secondary never participates.
    path_d = _ripple_lock_project(
        tmp_path / "ripple_not_sync.movix",
        secondary_start=Time.seconds(4),
        secondary_sync_locked=False,
    )
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path_d)
        timeline.ripple_trim_clip_end("clip-1", -_PIXELS_PER_SECOND)
        workspace.wait_for(
            lambda: _item(session, "clip-1").timeline_range.duration
            == Time.seconds(1),
            description="non-participating secondary to stay absolute",
            observe=lambda: _item(session, "clip-1").timeline_range,
        )
        assert _item(session, "clip-2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
    finally:
        _dispose(window, qt_application)


def test_audio_only_clip_owns_an_independent_media_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _audio_only_project(tmp_path / "audio_only.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        # No hidden companion Track: the audio-only Clip has exactly one owning
        # MEDIA Track and is the single visible lane.
        assert timeline.visible_track_ids() == ("track-m1",)
        clip = _item(session, "clip-a")
        assert tuple(element.id for element in clip.elements) == (
            "clip-a-audio",
        )

        timeline.toggle_track_lock(timeline.track_index("track-m1"))
        workspace.wait_for(
            lambda: _track(session, "track-m1").locked is True,
            description="audio-only MEDIA track to become locked",
            observe=lambda: _track(session, "track-m1").locked,
        )
        entries = session.observe().editing.history.entry_count
        timeline.select_clip("clip-a")
        timeline.press_delete_key()
        workspace.process_events()
        assert session.observe().editing.history.entry_count == entries
        assert len(_track(session, "track-m1").items) == 1
    finally:
        _dispose(window, qt_application)


def test_multi_media_track_lock_controls_are_independent(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _multi_track_project(tmp_path / "multi_track.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="three MEDIA lanes rendered",
            observe=timeline.track_count,
        )
        # Secondary video lanes render above the main lane, ordered by the
        # canonical bottom-to-top layer order (``track-m3`` owns the highest
        # video index, so it is both the top layer and the top lane); every
        # control is addressed by Track identity below.
        assert timeline.visible_track_ids() == (
            "track-m3",
            "track-m2",
            "track-m1",
        )
        launchers = {
            track_id: timeline.track_index(track_id)
            for track_id in ("track-m1", "track-m2", "track-m3")
        }
        assert [
            timeline.track_lock_active(launchers[track_id])
            for track_id in ("track-m1", "track-m2", "track-m3")
        ] == [False, False, False]

        # Locking M2 leaves M1/M3 untouched and only blocks M2's own Clip.
        timeline.toggle_track_lock(launchers["track-m2"])
        workspace.wait_for(
            lambda: _track(session, "track-m2").locked is True,
            description="M2 to become locked",
            observe=lambda: _track(session, "track-m2").locked,
        )
        assert timeline.track_lock_active(
            timeline.track_index("track-m1")
        ) is False
        assert timeline.track_lock_active(
            timeline.track_index("track-m2")
        ) is True
        assert timeline.track_lock_active(
            timeline.track_index("track-m3")
        ) is False
        assert _track(session, "track-m1").locked is False
        assert _track(session, "track-m3").locked is False

        entries = session.observe().editing.history.entry_count
        timeline.select_clip("clip-2")
        timeline.press_delete_key()
        workspace.process_events()
        assert session.observe().editing.history.entry_count == entries
        assert len(_track(session, "track-m2").items) == 1

        # An unlocked neighbour's Clip still deletes normally, and the Track it
        # emptied is removed in the same entry (``TE-REQ-017``).
        timeline.select_clip("clip-1")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: _track_ids(session) == ("track-m2", "track-m3"),
            description="unlocked M1 Clip to delete with its emptied Track",
            observe=lambda: _track_ids(session),
        )
    finally:
        _dispose(window, qt_application)


def test_track_lock_state_is_isolated_between_tabs(
    qt_application: object,
    tmp_path: Path,
) -> None:
    import shutil

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_a = _basic_lock_project(tmp_path / "tab_a.movix")
    project_b = tmp_path / "tab_b.movix"
    shutil.copy2(project_a, project_b)

    window = WorkspaceWindow()
    try:
        assert window.open_project(project_a) is not None
        assert window.open_project(project_b) is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="2 tracks rendered in the active tab",
            observe=timeline.track_count,
        )
        session_b = _current_session(window)

        workspace.select_tab(0)
        qt_application.processEvents()
        session_a = _current_session(window)
        assert (
            session_a.observe().state.session_id
            != session_b.observe().state.session_id
        )
        timeline_a = workspace.timeline()
        workspace.wait_for(
            lambda: timeline_a.track_count() == 2,
            description="2 tracks rendered in tab A",
            observe=timeline_a.track_count,
        )

        timeline_a.toggle_track_lock(0)
        workspace.wait_for(
            lambda: _track(session_a, "track-m1").locked is True,
            description="tab A track to become locked",
            observe=lambda: _track(session_a, "track-m1").locked,
        )

        workspace.select_tab(1)
        qt_application.processEvents()
        assert _track(session_b, "track-m1").locked is False
        assert session_b.observe().editing.history.entry_count == 0
        assert session_b.observe().state.is_dirty is False
        timeline_b = workspace.timeline()
        assert timeline_b.track_lock_active(0) is False
    finally:
        _dispose(window, qt_application)
