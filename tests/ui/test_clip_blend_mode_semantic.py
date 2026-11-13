"""Real Workspace blend-mode control semantics.

Owner: ``movix.ui.qt``. These tests drive the real Inspector combo box through
the Workspace semantic Driver; the control only emits intent, and every
observable result comes from the real command -> editing transaction -> history
path. Multi-selection and a locked Track never batch-write the Project.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    ClipBlendMode,
    ContainerStreamBinding,
    FrameRate,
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
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._clip import Clip, ClipCompositing, VideoElement  # noqa: E402
from movix.core._project_codec import project_to_bytes  # noqa: E402
from tests.preflight.expected_media_support import (  # noqa: E402
    expected_media_baseline,
)

_EDIT_RATE = FrameRate(25)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _project(path: Path, *, locked_top: bool = False) -> Path:
    project = Project.create(
        name="Blend workspace",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    media_path = path.parent / "clip.mov"
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media_path.resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(1),
                frame_rate=_EDIT_RATE,
                display_transform=VideoDisplayTransform(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        expected_media_baseline=expected_media_baseline(),
        confirmed_stream_ids=("video-0",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v1")
    editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.MEDIA,
        locked=locked_top,
    )
    for clip_id, track_id in (("clip-v1", "track-v1"), ("clip-v2", "track-v2")):
        element = VideoElement(
            f"{clip_id}-element",
            "asset-1",
            "video-0",
            TimeRange(Time.zero(), Time.seconds(1)),
            TimeRange(Time.zero(), Time.seconds(1)),
        )
        editor.insert_clip(
            track_id,
            Clip(
                id=clip_id,
                name=clip_id,
                timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
                elements=(element,),
                primary_element_id=element.id,
                compositing=ClipCompositing(),
            ),
        )
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _blend(session: object, clip_id: str = "clip-v2") -> ClipBlendMode:
    clip = session.observe().project.timeline.get_clip(clip_id)
    assert clip.compositing is not None
    return clip.compositing.blend_mode


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 2,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    assert timeline.visible_track_count() >= 2
    return workspace, timeline, _current_session(window)


def _select(window: object, application: object, path: Path, clip_id: str = "clip-v2"):
    workspace, timeline, session = _open(window, application, path)
    preview = workspace.preview()
    timeline.select_clip(clip_id)
    workspace.wait_for(
        lambda: preview.composition_projection() is not None,
        description="compositing projection to appear",
        observe=lambda: preview.composition_projection(),
    )
    return workspace, timeline, session, preview


def test_blend_control_commits_one_entry_per_mode(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "blend_ui.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session, preview = _select(window, qt_application, path)
        baseline = session.observe()
        assert preview.blend_mode() is ClipBlendMode.NORMAL
        assert preview.blend_mode_text() == "Normal"
        assert preview.blend_mode_enabled()

        # Reset at the default Normal is a no-op with no history/dirty change.
        preview.reset_compositing(blend=True)
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state

        preview.select_blend_mode(ClipBlendMode.MULTIPLY)
        workspace.wait_for(
            lambda: _blend(session) is ClipBlendMode.MULTIPLY,
            description="Multiply to commit",
            observe=lambda: _blend(session),
        )
        after = session.observe()
        assert after.editing.history.entry_count == 1
        assert after.state.project_revision == baseline.state.project_revision + 1
        assert after.state.is_dirty
        assert _blend(session, "clip-v1") is ClipBlendMode.NORMAL

        # Choosing the current mode again is an unchanged submission.
        preview.select_blend_mode(ClipBlendMode.MULTIPLY)
        assert session.observe().editing == after.editing
        assert session.observe().state == after.state

        preview.select_blend_mode(ClipBlendMode.OVERLAY)
        workspace.wait_for(
            lambda: _blend(session) is ClipBlendMode.OVERLAY,
            description="Overlay to commit",
        )
        preview.select_blend_mode(ClipBlendMode.SCREEN)
        workspace.wait_for(
            lambda: _blend(session) is ClipBlendMode.SCREEN,
            description="Screen to commit",
        )
        assert session.observe().editing.history.entry_count == 3

        preview.reset_compositing(blend=True)
        workspace.wait_for(
            lambda: _blend(session) is ClipBlendMode.NORMAL,
            description="Reset blend to Normal",
        )
        assert session.observe().editing.history.entry_count == 4

        timeline.click_undo()
        workspace.wait_for(
            lambda: _blend(session) is ClipBlendMode.SCREEN,
            description="Undo restores Screen",
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _blend(session) is ClipBlendMode.NORMAL,
            description="Redo restores Normal",
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_locked_track_disables_control_and_shows_reason(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "blend_locked.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session, preview = _select(window, qt_application, path)
        baseline = session.observe()
        timeline.toggle_track_lock(timeline.track_index("track-v2"))
        workspace.wait_for(
            lambda: (
                session.observe().project.timeline.get_track("track-v2").locked
                is True
                and not preview.blend_mode_enabled()
            ),
            description="locked Track to disable the blend control",
            observe=preview.blend_mode_enabled,
        )
        assert preview.blend_feedback_text() != ""
        assert preview.blend_mode() is ClipBlendMode.NORMAL
        locked = session.observe()
        # The lock itself is one history entry; no blend submission follows it.
        assert (
            locked.editing.history.entry_count
            == baseline.editing.history.entry_count + 1
        )
        assert _blend(session) is ClipBlendMode.NORMAL
        assert session.observe().editing == locked.editing
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_multi_selection_hides_blend_control_without_batch_write(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "blend_multi.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session, preview = _select(window, qt_application, path)
        preview.select_blend_mode(ClipBlendMode.MULTIPLY)
        workspace.wait_for(
            lambda: _blend(session) is ClipBlendMode.MULTIPLY,
            description="single selection to commit Multiply",
        )
        frozen = session.observe()

        # A short clip can be narrower than the playhead hit lane in the
        # reference layout. Use the real zoom control before its body intent.
        timeline.focus_timeline()
        timeline.zoom_in_until_scale_at_least(0.5)
        timeline.toggle_clip_selection("clip-v1")
        workspace.wait_for(
            lambda: len(timeline.selected_clip_ids()) == 2,
            description="Ctrl-click to select both Clips",
            observe=timeline.selected_clip_ids,
        )
        workspace.wait_for(
            lambda: preview.composition_projection() is None,
            description="multi-selection to clear the single-Clip editor",
        )
        assert not preview.blend_mode_enabled()
        assert session.observe().editing == frozen.editing
        assert session.observe().state == frozen.state
        assert _blend(session) is ClipBlendMode.MULTIPLY
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_blend_mode_survives_save_reopen_and_save_as(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "blend_save.movix")
    window = WorkspaceWindow()
    try:
        workspace, _, session, preview = _select(window, qt_application, path)
        preview.select_blend_mode(ClipBlendMode.OVERLAY)
        workspace.wait_for(
            lambda: _blend(session) is ClipBlendMode.OVERLAY,
            description="Overlay to commit before save",
        )
        assert window.save_current() is not None
        workspace.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="save to clear dirty",
        )

        reopened = WorkspaceWindow()
        try:
            assert reopened.open_project(path) is not None
            reopened.resize(1_920, 1_080)
            reopened.show()
            qt_application.processEvents()
            project = _current_session(reopened).observe().project
            assert (
                project.timeline.get_clip("clip-v2").compositing.blend_mode
                is ClipBlendMode.OVERLAY
            )
        finally:
            reopened.close()

        new_path = tmp_path / "blend_save_as.movix"
        assert window.save_current_as(new_path) is not None
        reopened = WorkspaceWindow()
        try:
            assert reopened.open_project(new_path) is not None
            qt_application.processEvents()
            project = _current_session(reopened).observe().project
            assert (
                project.timeline.get_clip("clip-v2").compositing.blend_mode
                is ClipBlendMode.OVERLAY
            )
        finally:
            reopened.close()
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_stale_revision_discards_blend_submission(
    qt_application: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "blend_stale.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session, preview = _select(window, qt_application, path)
        preview.set_compositing_field("movix-preview-opacity", "1/2")
        workspace.wait_for(
            lambda: session.observe().project.timeline.get_clip(
                "clip-v2"
            ).compositing.opacity
            == Fraction(1, 2),
            description="opacity edit to establish history",
        )
        input_method = qt_application.inputMethod()
        commit = input_method.commit
        intervened = False

        def commit_with_undo() -> None:
            nonlocal intervened
            commit()
            if not intervened:
                intervened = True
                timeline.click_undo()

        monkeypatch.setattr(input_method, "commit", commit_with_undo)
        before = session.observe()
        preview.select_blend_mode(ClipBlendMode.SCREEN)
        assert intervened
        assert _blend(session) is ClipBlendMode.NORMAL
        assert preview.blend_feedback_text() != ""
        after = session.observe()
        assert (
            after.project.timeline.get_clip("clip-v2").compositing.opacity
            == Fraction(1)
        )
        # The intervening Undo is the only committed change; the blend draft
        # never adds a history entry.
        assert (
            after.editing.history.entry_count
            == before.editing.history.entry_count
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
