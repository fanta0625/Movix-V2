"""Effects and transitions use the real timed-rectangle gesture path."""

from pathlib import Path

import pytest

from movix.core import FrameRate, Time
from tests.ui.test_qt_workspace_library_add_semantic import _dispose
from tests.ui.test_transition_edit_semantic import (
    _open, _real_cut_project, _session, _write,
)

pytestmark = pytest.mark.usefixtures("fails_on_slot_exception")
_RATE = FrameRate(25)


def _drag(workspace, key, frames, fraction=0.5, cancel=False):
    timeline = workspace.timeline()
    timeline.press_caption_cue(key, fraction=fraction)
    assert timeline.active_caption_cue_drag(), (timeline.caption_cue_pointer_visual(), timeline.caption_cue_target(key))
    timeline.move_drag_pointer(
        dx=timeline.window_pixels_for_seconds(Time.frames(frames, _RATE)),
    )
    if cancel:
        timeline.cancel_drag_with_escape()
    else:
        timeline.release_drag_pointer()
    workspace.process_events()


def test_effect_overlay_move_trim_cancel_undo_and_reopen(qt_application, tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "effects.movix", _real_cut_project())
    window = WorkspaceWindow()
    reopened = None
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        workspace.drag_library_card_to_clip("effects", "blur", timeline, "clip-0")
        effect = session.observe().project.timeline.get_clip("clip-0").effects[0]
        key = timeline.effect_overlay_visual_key("clip-0", effect.id)
        assert timeline.caption_cue_rendered_geometry(key)["visible"]
        before = session.observe()
        _drag(workspace, key, -8, fraction=1.0)
        span = session.observe().project.timeline.get_clip("clip-0").effects[0].active_range
        assert span is not None, (timeline.last_caption_cue_request(), timeline.caption_cue_pointer_visual(), timeline.caption_cue_drag_visual(), window.statusBar().currentMessage())
        assert span.start == Time.zero()
        assert span.duration == Time.frames(17, _RATE)
        assert session.observe().editing.history.entry_count == before.editing.history.entry_count + 1
        _drag(workspace, key, 5)
        moved = session.observe().project.timeline.get_clip("clip-0").effects[0]
        assert moved.active_range.start == Time.frames(5, _RATE)
        stable = session.observe()
        _drag(workspace, key, -4, cancel=True)
        assert session.observe().editing == stable.editing
        assert session.observe().state == stable.state
        timeline.focus_timeline()
        timeline.click_undo()
        assert session.observe().project.timeline.get_clip("clip-0").effects[0].active_range == span
        timeline.click_redo()
        workspace.save_current_project()
        reopened = WorkspaceWindow()
        _open(reopened, qt_application, path)
        assert _session(reopened).observe().project.timeline.get_clip("clip-0").effects[0] == moved
        assert len(session.observe().project.timeline.tracks) == 1
    finally:
        if reopened is not None:
            _dispose(reopened, qt_application)
        _dispose(window, qt_application)


def test_transition_overlay_moves_and_trims_through_fresh_admission(qt_application, tmp_path: Path):
    from movix.core import transition_program_range
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "transition.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        workspace.drag_library_card_to_clip(
            "transitions", "cross_dissolve", timeline, "clip-0", edge="end",
        )
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="transition drop committed", timeout_ms=15000,
        )
        original = session.observe().project.timeline.transitions[0]
        key = timeline.caption_cue_visual_key(original.id)
        before = session.observe().editing.history.entry_count
        _drag(workspace, key, 3)
        workspace.wait_for(
            lambda: session.observe().project.timeline.transitions[0].offset_frames != 0,
            description="moved transition admitted", timeout_ms=15000,
            observe=workspace.transition_media_status,
        )
        moved = session.observe().project.timeline.transitions[0]
        assert moved.offset_frames == 3
        assert session.observe().editing.history.entry_count == before + 1
        assert moved.left_clip_id == original.left_clip_id
        assert moved.right_clip_id == original.right_clip_id
        span = transition_program_range(session.observe().project, moved)
        assert span.start == transition_program_range(session.observe().project, original).start + Time.frames(3, _RATE)
        _drag(workspace, key, -4, fraction=1.0)
        workspace.wait_for(
            lambda: session.observe().project.timeline.transitions[0].duration_frames == 21,
            description="trimmed transition admitted", timeout_ms=15000,
            observe=workspace.transition_media_status,
        )
        stable = session.observe()
        _drag(workspace, key, -3, cancel=True)
        assert session.observe().editing == stable.editing
        timeline.focus_timeline()
        timeline.click_undo()
        assert session.observe().project.timeline.transitions[0] == moved
        timeline.click_redo()
        workspace.save_current_project()
        from movix.core._project_codec import project_from_bytes
        from tests.core.support import project_document_context
        loaded = project_from_bytes(path.read_bytes(), source_context=project_document_context(path))
        assert loaded.timeline.transitions[0] == stable.project.timeline.transitions[0]
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("kind,tool", [("clip_effect", "blur"), ("transition", "cross_dissolve")])
def test_delete_overlay_keeps_video_clips_and_is_undoable(qt_application, tmp_path, kind, tool):
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "delete.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        workspace.drag_library_card_to_clip(
            "effects" if kind == "clip_effect" else "transitions", tool,
            timeline, "clip-0", edge="center" if kind == "clip_effect" else "end",
        )
        workspace.wait_for(
            lambda: bool(session.observe().project.timeline.transitions)
            if kind == "transition" else bool(session.observe().project.timeline.get_clip("clip-0").effects),
            description="overlay created", timeout_ms=15000,
        )
        if kind == "clip_effect":
            identity = session.observe().project.timeline.get_clip("clip-0").effects[0].id
            key = timeline.effect_overlay_visual_key("clip-0", identity)
        else:
            identity = session.observe().project.timeline.transitions[0].id
            key = timeline.caption_cue_visual_key(identity)
        timeline.click_caption_cue(key)
        before = session.observe()
        timeline.press_delete_key()
        after = session.observe()
        assert len(after.project.timeline.clips) == 2
        assert after.editing.history.entry_count == before.editing.history.entry_count + 1
        if kind == "clip_effect":
            assert after.project.timeline.get_clip("clip-0").effects == ()
        else:
            assert after.project.timeline.transitions == ()
        timeline.click_undo()
        assert session.observe().project.timeline.get_clip("clip-0").effects == before.project.timeline.get_clip("clip-0").effects
        assert session.observe().project.timeline.transitions == before.project.timeline.transitions
    finally:
        _dispose(window, qt_application)


def test_effect_inspector_selection_highlights_its_overlay(qt_application, tmp_path):
    from tests.ui.test_qt_workspace_library_add_semantic import _open_effects

    window, workspace, timeline, session, preview = _open_effects(
        qt_application, tmp_path,
    )
    try:
        for tool in ("blur", "sharpen"):
            workspace.drag_library_card_to_clip(
                "effects", tool, timeline, "clip-v1",
            )
        effects = session.observe().project.timeline.get_clip("clip-v1").effects
        assert len(effects) == 2
        first = timeline.effect_overlay_visual_key("clip-v1", effects[0].id)
        second = timeline.effect_overlay_visual_key("clip-v1", effects[1].id)
        timeline.click_caption_cue(first)
        assert timeline.selected_caption_cue_visual_key() == first
        before = session.observe()
        preview.select_effect_row(1)
        workspace.wait_for(
            lambda: timeline.selected_caption_cue_visual_key() == second,
            description="Inspector effect selection projected to timeline",
        )
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
    finally:
        _dispose(window, qt_application)


def test_locked_effect_overlay_cannot_arm_or_change_project(qt_application, tmp_path):
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "locked.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        workspace.drag_library_card_to_clip("effects", "blur", timeline, "clip-0")
        identity = session.observe().project.timeline.get_clip("clip-0").effects[0].id
        timeline.toggle_track_lock(0)
        baseline = session.observe()
        key = timeline.effect_overlay_visual_key("clip-0", identity)
        timeline.press_caption_cue(key)
        assert not timeline.active_caption_cue_drag()
        timeline.move_drag_pointer(dx=timeline.window_pixels_for_seconds(Time.frames(5, _RATE)))
        timeline.release_drag_pointer()
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
    finally:
        _dispose(window, qt_application)
