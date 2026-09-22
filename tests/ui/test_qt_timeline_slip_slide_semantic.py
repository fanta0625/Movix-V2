"""Semantic Qt UI tests for atomic slip and slide Timeline gestures.

Drives real pointer gestures through the Qt Quick adapter: Ctrl+body for slip
and Ctrl+Shift+body for slide.  Asserts source-window movement, neighbour
absorption, one history transaction, linked A/V atomicity and Escape
cancellation with zero side effects.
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
from movix.core._project_codec import project_to_bytes

from tests.ui.support.composite import av_clip, video_clip

_PIXELS_PER_SECOND = 100
# The default per-tab viewport spans about 300 seconds, so one frame maps to far
# less than a logical pixel. Slip/slide deltas are exact source and program
# times, so a precise test first establishes an expressible density through the
# real Zoom In tool instead of assuming the retired 1x default.
_MIN_SCALE = 1.2


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _base_project(name: str, path: Path) -> Project:
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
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


def _slide_project(path: Path) -> Path:
    """Video clips: [1s,3s), [3s,5s), [5s,7s) with source handles."""

    project = _base_project("Slip Slide", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(1),
            source_start=Time.seconds(2),
        ),
    )
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-v2",
            "asset-1",
            "video-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(3),
            source_start=Time.seconds(8),
        ),
    )
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-v3",
            "asset-1",
            "video-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(5),
            source_start=Time.seconds(12),
        ),
    )
    return _write(path, project)


def _linked_project(path: Path) -> Path:
    project = _base_project("Slip Slide Linked", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    for index, at in enumerate(
        (Time.seconds(1), Time.seconds(3), Time.seconds(5)),
        start=1,
    ):
        editor.insert_clip(
            "track-v1",
            av_clip(
                f"clip-v{index}",
                "asset-1",
                "video-0",
                "audio-0",
                duration=Time.seconds(2),
                timeline_start=at,
                source_start=Time.seconds(2),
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


def _item(session: object, clip_id: str):
    return session.observe().project.timeline.get_clip(clip_id)


def _source(session: object, clip_id: str) -> TimeRange:
    return _item(session, clip_id).elements[0].source_range


def _audio_source(session: object, clip_id: str) -> TimeRange:
    clip = _item(session, clip_id)
    element = next(e for e in clip.elements if e.kind.value == "audio")
    return element.source_range


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    _prepare_precise_density(timeline)
    return workspace, timeline, _current_session(window)


def _prepare_precise_density(timeline: object) -> None:
    """Establish an expressible density through the real toolbar control."""

    timeline.zoom_in_until_scale_at_least(_MIN_SCALE)


def _one_second_window_pixels(timeline: object) -> float:
    """Window-pixel pointer delta that means exactly one second."""

    return timeline.window_pixels_for_seconds(1.0)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_semantic_slip_shifts_source_window_only(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slip.movix"),
        )
        before = session.observe()
        playhead = timeline.playhead()
        scale = timeline.viewport_scale()

        # Ctrl+body drag right by 1s moves the source window, not the card.
        timeline.slip_clip("clip-v1", _one_second_window_pixels(timeline))

        workspace.wait_for(
            lambda: _source(session, "clip-v1").start
            == Time.seconds(3),
            description="Slip to move the source window",
            observe=lambda: _source(session, "clip-v1"),
        )
        after = session.observe()
        assert _source(session, "clip-v1") == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True
        assert timeline.playhead() == playhead
        assert timeline.viewport_scale() == scale
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_moves_card_and_adjusts_neighbours(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slide.movix"),
        )
        before = session.observe()
        playhead = timeline.playhead()

        # Ctrl+Shift+body drag right by 1s.
        timeline.slide_clip("clip-v2", _one_second_window_pixels(timeline))

        workspace.wait_for(
            lambda: _item(session, "clip-v3").timeline_range.start
            == Time.seconds(6),
            description="Slide to move the card and both neighbours",
            observe=lambda: _item(session, "clip-v3").timeline_range,
        )
        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(3)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
        assert _item(session, "clip-v3").timeline_range == TimeRange(
            Time.seconds(6), Time.seconds(1)
        )
        # Program end is unchanged.
        assert _item(session, "clip-v3").timeline_range.end == Time.seconds(7)
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert timeline.playhead() == playhead
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_slip_linked_keeps_common_program_range(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project(tmp_path / "slip-linked.movix"),
        )

        timeline.slip_clip("clip-v1", _one_second_window_pixels(timeline))

        workspace.wait_for(
            lambda: _audio_source(session, "clip-v1").start
            == Time.seconds(3),
            description="Slip to shift both linked source windows",
            observe=lambda: _audio_source(session, "clip-v1"),
        )
        after = session.observe()
        assert _source(session, "clip-v1") == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _audio_source(session, "clip-v1") == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_linked_adjusts_all_pair_members(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project(tmp_path / "slide-linked.movix"),
        )

        timeline.slide_clip("clip-v2", _one_second_window_pixels(timeline))

        workspace.wait_for(
            lambda: _item(session, "clip-v3").timeline_range.start
            == Time.seconds(6),
            description="Slide to move the linked card and neighbours",
            observe=lambda: _item(session, "clip-v3").timeline_range,
        )
        after = session.observe()
        # Middle card moved; left extended; right trimmed; every card keeps both
        # its video and audio Element.
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(3)
        )
        assert _item(session, "clip-v3").timeline_range == TimeRange(
            Time.seconds(6), Time.seconds(1)
        )
        for clip_id in ("clip-v1", "clip-v2", "clip-v3"):
            assert {element.kind.value for element in _item(session, clip_id).elements} == {
                "video",
                "audio",
            }
        assert after.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_slip_escape_cancels_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slip-cancel.movix"),
        )
        before = session.observe()

        timeline.slip_clip(
            "clip-v1",
            _one_second_window_pixels(timeline),
            cancel=True,
        )

        after = session.observe()
        assert _source(session, "clip-v1") == TimeRange(
            Time.seconds(2), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_escape_cancels_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slide-cancel.movix"),
        )
        before = session.observe()

        timeline.slide_clip(
            "clip-v2",
            _one_second_window_pixels(timeline),
            cancel=True,
        )

        after = session.observe()
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _item(session, "clip-v3").timeline_range == TimeRange(
            Time.seconds(5), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_at_sequence_start_rejects_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slide-reject.movix"),
        )
        before = session.observe()

        # clip-v1 has no adjacent left Clip, so the slide binding is not
        # offered and the gesture must not mutate the Project.
        timeline.slide_clip("clip-v1", _one_second_window_pixels(timeline))

        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)


def test_semantic_slip_tab_isolation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "first.movix"),
        )
        window.open_project(_slide_project(tmp_path / "second.movix"))
        second = workspace.timeline()
        workspace.wait_for(
            lambda: second.visible_track_count() >= 1,
            description="second tab tracks to appear",
            observe=second.visible_track_count,
        )
        second_session = _current_session(window)
        _prepare_precise_density(second)

        second.slip_clip("clip-v1", _one_second_window_pixels(second))
        workspace.wait_for(
            lambda: second_session.observe().editing.history.entry_count == 1,
            description="slip commit in the second tab",
        )

        # The other tab keeps its own Project, history and source window.
        assert session.observe().editing.history.entry_count == 0
        assert _source(session, "clip-v1") == TimeRange(
            Time.seconds(2), Time.seconds(2)
        )
        assert second_session.observe().state.project_revision >= 1
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_tab_switch_cancels_without_late_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "switch-first.movix"),
        )
        window.open_project(_slide_project(tmp_path / "switch-second.movix"))
        second = workspace.timeline()
        workspace.wait_for(
            lambda: second.visible_track_count() >= 1,
            description="second tab tracks to appear",
            observe=second.visible_track_count,
        )
        second_session = _current_session(window)
        _prepare_precise_density(second)

        second.press_advanced_body("clip-v2", slide=True)
        second.move_drag_pointer(dx=_one_second_window_pixels(second))

        state = window.workspace.observe()
        first_tab = next(tab for tab in state.tabs if not tab.is_current)
        window.tab_widget.setCurrentWidget(
            window._tabs_by_id[first_tab.tab_id].page
        )
        qt_application.processEvents()

        assert second_session.observe().editing.history.entry_count == 0
        assert _item(second_session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_semantic_slip_survives_save_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.core._project_codec import project_from_bytes
    from movix.ui.qt import WorkspaceWindow

    path = _slide_project(tmp_path / "slip-save.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.slip_clip("clip-v1", _one_second_window_pixels(timeline))
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="slip commit before save",
        )
        assert session.observe().state.is_dirty is True

        window._actions["save"].trigger()
        qt_application.processEvents()
        assert session.observe().state.is_dirty is False

        context = ProjectDocumentContext(
            _flavor(),
            str(path.resolve()).replace("\\", "/"),
        )
        reopened = project_from_bytes(
            path.read_bytes(),
            source_context=context,
        )
        assert reopened.timeline.get_clip("clip-v1").elements[0].source_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert reopened.timeline.get_clip("clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
    finally:
        _dispose(window, qt_application)


def test_ctrl_click_still_toggles_multi_selection(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Ctrl body click stays a multi-select toggle with no edit or history."""

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "ctrl-click.movix"),
        )
        before = session.observe()

        timeline.select_clip("clip-v1")
        assert timeline.selected_clip_ids() == ("clip-v1",)

        # Ctrl+click an unselected body adds the Clip and arms no gesture.
        timeline.toggle_clip_selection("clip-v2")
        assert set(timeline.selected_clip_ids()) == {"clip-v1", "clip-v2"}
        assert timeline.pointer_mode() is None

        # Ctrl+click an already selected body toggles it back off.
        timeline.toggle_clip_selection("clip-v1")
        assert timeline.selected_clip_ids() == ("clip-v2",)
        assert timeline.pointer_mode() is None

        after = session.observe()
        assert (
            after.editing.history.entry_count
            == before.editing.history.entry_count
        )
        assert after.state.project_revision == before.state.project_revision
        assert after.project.timeline.get_clip("clip-v1").elements[0].source_range == (
            before.project.timeline.get_clip("clip-v1").elements[0].source_range
        )
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("preselected", [False, True])
def test_ctrl_drag_slips_card_whether_selected_or_not(
    qt_application: object,
    tmp_path: Path,
    preselected: bool,
) -> None:
    """Ctrl body drag always arms slip, selected before the press or not."""

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / f"slip-selected-{preselected}.movix"),
        )
        before = session.observe()
        if preselected:
            timeline.select_clip("clip-v1")
            assert timeline.selected_clip_ids() == ("clip-v1",)

        timeline.press_advanced_body("clip-v1", slide=False)
        assert timeline.pointer_mode() == "slip"
        timeline.move_drag_pointer(dx=_one_second_window_pixels(timeline))
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _source(session, "clip-v1").start
            == Time.seconds(3),
            description="slip to commit for the pressed card",
            observe=lambda: _source(session, "clip-v1"),
        )
        after = session.observe()
        assert _source(session, "clip-v1") == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        assert after.state.project_revision == (
            before.state.project_revision + 1
        )
        assert "clip-v1" in timeline.selected_clip_ids()

        timeline.click_undo()
        workspace.wait_for(
            lambda: _source(session, "clip-v1").start
            == Time.seconds(2),
            description="undo restores the source window",
            observe=lambda: _source(session, "clip-v1"),
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _source(session, "clip-v1").start
            == Time.seconds(3),
            description="redo restores the slipped source window",
            observe=lambda: _source(session, "clip-v1"),
        )
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("preselected", [False, True])
def test_ctrl_shift_drag_slides_card_whether_selected_or_not(
    qt_application: object,
    tmp_path: Path,
    preselected: bool,
) -> None:
    """Ctrl+Shift body drag always arms slide, selected before the press or not."""

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / f"slide-selected-{preselected}.movix"),
        )
        before = session.observe()
        if preselected:
            timeline.select_clip("clip-v2")
            assert timeline.selected_clip_ids() == ("clip-v2",)

        timeline.press_advanced_body("clip-v2", slide=True)
        assert timeline.pointer_mode() == "slide"
        timeline.move_drag_pointer(dx=_one_second_window_pixels(timeline))
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v3").timeline_range.start
            == Time.seconds(6),
            description="slide to commit for the pressed card",
            observe=lambda: _item(session, "clip-v3").timeline_range,
        )
        after = session.observe()
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        assert "clip-v2" in timeline.selected_clip_ids()
    finally:
        _dispose(window, qt_application)


def test_slip_multi_selection_edits_only_the_pointer_primary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A slip on a multi-selection only edits the pressed pointer primary."""

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slip-multi.movix"),
        )
        before = session.observe()
        other_source = _source(session, "clip-v1")
        other_timeline = _item(session, "clip-v1").timeline_range

        timeline.select_clip("clip-v1")
        timeline.toggle_clip_selection("clip-v2")
        assert set(timeline.selected_clip_ids()) == {"clip-v1", "clip-v2"}

        timeline.press_advanced_body("clip-v2", slide=False)
        assert timeline.pointer_mode() == "slip"
        assert timeline.pointer_visual_key() == timeline.card_visual_key(
            "clip-v2"
        )
        timeline.move_drag_pointer(dx=_one_second_window_pixels(timeline))
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _source(session, "clip-v2").start
            == Time.seconds(9),
            description="slip to move only the pointer primary source window",
            observe=lambda: _source(session, "clip-v2"),
        )
        after = session.observe()
        assert _source(session, "clip-v2") == TimeRange(
            Time.seconds(9), Time.seconds(2)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        # The other selected Clip is never edited.
        assert _source(session, "clip-v1") == other_source
        assert _item(session, "clip-v1").timeline_range == other_timeline
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        assert set(timeline.selected_clip_ids()) == {"clip-v1", "clip-v2"}
    finally:
        _dispose(window, qt_application)


def test_slip_stale_revision_rejects_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A competing edit before release rejects the armed slip with no change."""

    from movix.editing import ProjectEditRequest
    from movix.editing.project_edits import ReplaceProgramSettingsEdit
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slip-stale.movix"),
        )
        source_before = _source(session, "clip-v1")

        timeline.press_advanced_body("clip-v1", slide=False)
        assert timeline.pointer_mode() == "slip"
        timeline.move_drag_pointer(dx=_one_second_window_pixels(timeline))

        observation = session.observe()
        competing = session.editing.execute(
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
        timeline.release_drag_pointer()

        after = session.observe()
        assert _source(session, "clip-v1") == source_before
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert after.editing.history.entry_count == (
            observation.editing.history.entry_count + 1
        )
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)
