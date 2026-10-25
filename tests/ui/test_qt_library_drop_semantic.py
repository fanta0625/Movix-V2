"""Library drops target rendered Clips, never the previous selection."""

from pathlib import Path

import pytest

from tests.ui.test_qt_workspace_library_add_semantic import (
    _clip,
    _dispose,
    _open_effects,
)

pytestmark = pytest.mark.usefixtures("fails_on_slot_exception")


def test_transition_drop_on_cut_uses_real_admission(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_transition_edit_semantic import (
        _open, _real_cut_project, _session, _write,
    )

    path = _write(tmp_path / "drop.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        session = _session(window)
        before = session.observe().editing.history.entry_count
        workspace.open_transition_inspection()
        workspace.set_transition_duration(80)
        workspace.drag_library_card_to_clip(
            "transitions", "cross_dissolve", workspace.timeline(),
            "clip-0", edge="end",
        )
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="dropped transition admitted and committed",
            observe=lambda: (workspace.transition_controls(),
                             workspace.transition_media_status()),
            timeout_ms=15000,
        )
        transition = session.observe().project.timeline.transitions[0]
        assert transition.left_clip_id == "clip-0"
        assert transition.right_clip_id == "clip-1"
        assert transition.duration_frames == 25
        assert session.observe().editing.history.entry_count == before + 1
        timeline = workspace.timeline()
        timeline.focus_timeline()
        timeline.click_undo()
        assert session.observe().project.timeline.transitions == ()
        timeline.click_redo()
        assert session.observe().project.timeline.transitions == (transition,)
    finally:
        _dispose(window, qt_application)


def test_effect_drop_targets_hovered_clip_and_survives_reopen(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_transition_edit_semantic import (
        _open, _real_cut_project, _session, _write,
    )

    path = _write(tmp_path / "effect-target.movix", _real_cut_project())
    window = WorkspaceWindow()
    reopened = None
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        timeline.select_clip("clip-0")
        workspace.drag_library_card_to_clip(
            "effects", "blur", timeline, "clip-1",
        )
        assert _clip(session, "clip-0").effects == ()
        effect = _clip(session, "clip-1").effects[0]
        timeline.focus_timeline()
        timeline.click_undo()
        assert _clip(session, "clip-1").effects == ()
        timeline.click_redo()
        workspace.save_current_project()
        assert session.observe().state.is_dirty is False
        reopened = WorkspaceWindow()
        _open(reopened, qt_application, path)
        assert _clip(_session(reopened), "clip-1").effects == (effect,)
        assert _clip(_session(reopened), "clip-0").effects == ()
    finally:
        if reopened is not None:
            _dispose(reopened, qt_application)
        _dispose(window, qt_application)


def test_locked_clip_rejects_library_drop_without_edit(
    qt_application: object, tmp_path: Path,
) -> None:
    window, workspace, timeline, session, _ = _open_effects(
        qt_application, tmp_path
    )
    try:
        timeline.toggle_track_lock(0)
        before = session.observe()
        workspace.drag_library_card_to_clip(
            "effects", "blur", timeline, "clip-v1",
        )
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
    finally:
        _dispose(window, qt_application)


def test_switching_library_section_cancels_the_held_drop(
    qt_application: object, tmp_path: Path,
) -> None:
    window, workspace, timeline, session, _ = _open_effects(
        qt_application, tmp_path
    )
    try:
        before = session.observe()
        workspace.drag_library_card_to_clip(
            "effects", "blur", timeline, "clip-v1",
            before_release=lambda: workspace.open_library_section(
                "audio", keyboard=True,
            ),
        )
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("section,tool", [
    ("effects", "blur"), ("text", "title"),
])
def test_empty_area_or_cancelled_text_drop_never_creates_an_effect_track(
    qt_application: object, tmp_path: Path, section: str, tool: str,
) -> None:
    from movix.core import Time

    window, workspace, timeline, session, _ = _open_effects(
        qt_application, tmp_path
    )
    try:
        before = session.observe()
        workspace.drag_library_card_to_clip(
            section, tool, timeline, None, new_track_at=Time.seconds(3),
            cancel=section == "text",
        )
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("effect", ["crop", "blur", "sharpen"])
def test_effect_drop_commits_once(qt_application: object, tmp_path: Path,
                                  effect: str) -> None:
    window, workspace, timeline, session, _ = _open_effects(
        qt_application, tmp_path
    )
    try:
        before = session.observe().editing.history
        def while_held() -> None:
            assert session.observe().editing.history == before

        workspace.drag_library_card_to_clip(
            "effects", effect, timeline, "clip-v1",
            before_release=while_held,
        )
        workspace.wait_for(lambda: len(_clip(session).effects) == 1,
                           description="dropped effect committed")
        assert _clip(session).effects[0].kind.value == effect
        assert session.observe().editing.history.entry_count == (
            before.entry_count + 1
        )
    finally:
        _dispose(window, qt_application)


def test_cancelled_effect_drop_does_not_edit(qt_application: object,
                                           tmp_path: Path) -> None:
    window, workspace, timeline, session, _ = _open_effects(
        qt_application, tmp_path
    )
    try:
        before = session.observe()
        workspace.drag_library_card_to_clip(
            "effects", "blur", timeline, "clip-v1", cancel=True
        )
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("kind", ["title", "lower_third", "graphic"])
def test_text_drop_creates_track_and_object_in_one_edit(
    qt_application: object, tmp_path: Path, kind: str,
) -> None:
    from movix.core import Time

    window, workspace, timeline, session, _ = _open_effects(
        qt_application, tmp_path
    )
    try:
        before = session.observe().editing.history.entry_count
        timeline.zoom_in_until_scale_at_least(2)
        workspace.drag_library_card_to_clip(
            "text", kind, timeline, None, new_track_at=Time.seconds(3),
        )
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.graphics_tracks) == 1,
            description="text dropped on a new graphics lane",
        )
        track = session.observe().project.timeline.graphics_tracks[0]
        assert len(track.graphics.objects) == 1
        assert track.graphics.objects[0].timeline_range.start == Time.seconds(3)
        assert session.observe().editing.history.entry_count == before + 1
        timeline.focus_timeline()
        timeline.click_undo()
        assert session.observe().project.timeline.graphics_tracks == ()
        timeline.click_redo()
        assert len(session.observe().project.timeline.graphics_tracks) == 1
        accepted = session.observe()
        workspace.drag_library_card_to_clip(
            "text", kind, timeline, None, new_track_at=Time.seconds(3),
            track_index=1,
        )
        assert session.observe().editing == accepted.editing
        timeline.toggle_track_lock(1)
        locked = session.observe()
        workspace.drag_library_card_to_clip(
            "text", kind, timeline, None, new_track_at=Time.zero(),
            track_index=1,
        )
        assert session.observe().editing == locked.editing
    finally:
        _dispose(window, qt_application)
