"""Real-control Qt semantic proof of the composite Timeline consumer loop.

This drives the formal ``WorkspaceWindow`` through the shared semantic driver:
Open a v0.5 composite project, confirm the single card, select, drag/commit,
open the real per-Element Detach menu, detach one Element, Undo/Redo and
Save/Reopen. It is the product vertical slice that pure projection and Router
tests cannot replace.
"""

from __future__ import annotations

import importlib.util
import os
from fractions import Fraction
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
from tests.ui.support import WorkspaceDriver  # noqa: E402

_EDIT_RATE = FrameRate(25)


def _project() -> Project:
    project = Project.create(
        name="Composite Loop",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-loop",
        sequence_id="sequence-loop",
        timeline_id="timeline-loop",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/camera.mov"
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(2, StreamKind.AUDIO, 3),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-loop")
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    local = TimeRange(Time.zero(), Time.seconds(2))
    editor.insert_clip(
        "track-m1",
        Clip(
            id="clip-av",
            name="A/V Shot",
            timeline_range=TimeRange(Time.seconds(1), Time.seconds(2)),
            elements=(
                VideoElement(
                    "el-video",
                    "asset-1",
                    "stream-v",
                    local,
                    local,
                ),
                AudioElement(
                    "el-audio-1",
                    "asset-1",
                    "stream-a1",
                    local,
                    local,
                ),
                AudioElement(
                    "el-audio-2",
                    "asset-1",
                    "stream-a2",
                    local,
                    local,
                ),
            ),
            primary_element_id="el-video",
            compositing=ClipCompositing(),
        ),
    )
    return project


def _write(path: Path) -> Path:
    context = ProjectDocumentContext(
        (
            MediaPathFlavor.WINDOWS
            if os.name == "nt"
            else MediaPathFlavor.POSIX
        ),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(
        project_to_bytes(_project(), target_context=context)
    )
    return path


def _session(window: object):
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _open_window(path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    assert window.open_project(path) is not None
    window.show()
    workspace = workspace_driver(window)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered composite tracks to appear",
        observe=timeline.visible_track_count,
    )
    return window, workspace, timeline


def workspace_driver(window: object) -> WorkspaceDriver:
    from PySide6.QtWidgets import QApplication

    return WorkspaceDriver(
        window,
        application=QApplication.instance(),
    )


def test_composite_loop_open_card_select_move_detach_undo_save(
    qt_application: object,
    tmp_path: Path,
) -> None:
    path = _write(tmp_path / "loop.movix")
    window, workspace, timeline = _open_window(path)
    try:
        session = _session(window)
        project = session.observe().project
        # One composite Clip is exactly one visible card.
        assert timeline.rendered_card_count() == 1
        clip = project.timeline.get_clip("clip-av")
        assert tuple(element.id for element in clip.elements) == (
            "el-video",
            "el-audio-1",
            "el-audio-2",
        )

        # Selection returns the real Clip identity.
        timeline.select_clip("clip-av")
        assert timeline.selected_clip_ids() == ("clip-av",)

        # Body drag commits one exact Move through the shared history owner.
        # The main Media Track is magnetic and packed, so a rightward drag onto
        # the Clip's own end boundary is the documented identity move; a
        # leftward drag into the leading boundary commits a real reorder.
        before = session.observe()
        timeline.press_clip_body("clip-av")
        assert timeline.pointer_mode() == "move"
        timeline.move_drag_pointer(dx=-40)
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: session.observe().project.timeline.get_clip(
                "clip-av"
            ).timeline_range.start
            != before.project.timeline.get_clip("clip-av").timeline_range.start,
            description="composite card move to commit",
            observe=lambda: (
                session.observe()
                .project.timeline.get_clip("clip-av")
                .timeline_range
            ),
        )
        assert (
            session.observe()
            .editing.history.entry_count
            == before.editing.history.entry_count + 1
        )

        # Real per-Element Detach menu lists every Element plus Detach All.
        timeline.request_clip_detach_menu("clip-av")
        action_names = timeline.clip_detach_action_names()
        assert action_names == (
            "timelineDetachElement-el-video",
            "timelineDetachElement-el-audio-1",
            "timelineDetachElement-el-audio-2",
            "timelineDetachAll",
        )

        history_before_detach = session.observe().editing.history.entry_count
        timeline.click_clip_detach_action(
            "timelineDetachElement-el-audio-1"
        )
        workspace.wait_for(
            lambda: len(
                session.observe().project.timeline.get_clip("clip-av").elements
            )
            == 2,
            description="partial detach to commit",
            observe=lambda: len(
                session.observe().project.timeline.get_clip("clip-av").elements
            ),
        )
        detach_state = session.observe()
        assert (
            detach_state.editing.history.entry_count
            == history_before_detach + 1
        )
        assert tuple(
            element.id
            for element in detach_state.project.timeline.get_clip(
                "clip-av"
            ).elements
        ) == ("el-video", "el-audio-2")
        new_clip_ids = tuple(
            item.id
            for track in detach_state.project.timeline.tracks
            for item in track.items
            if item.id != "clip-av"
        )
        assert len(new_clip_ids) == 1

        # Undo/Redo restore the exact composite Clip identity.
        from PySide6.QtWidgets import QApplication

        window.undo_current()
        QApplication.processEvents()
        restored = session.observe().project.timeline.get_clip("clip-av")
        assert tuple(element.id for element in restored.elements) == (
            "el-video",
            "el-audio-1",
            "el-audio-2",
        )
        window.redo_current()
        QApplication.processEvents()
        redone = session.observe().project
        assert len(redone.timeline.get_clip("clip-av").elements) == 2

        # Save then Reopen the same document.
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

        from movix.ui.qt import WorkspaceWindow

        reopened_window = WorkspaceWindow()
        try:
            assert reopened_window.open_project(path) is not None
            reopened_window.show()
            QApplication.processEvents()
            reopened = _session(reopened_window).observe().project
            assert tuple(
                element.id
                for element in reopened.timeline.get_clip("clip-av").elements
            ) == ("el-video", "el-audio-2")
        finally:
            reopened_window.close()
    finally:
        window.close()
