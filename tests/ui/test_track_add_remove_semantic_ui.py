"""Semantic UI driver tests for Timeline Track Add/Remove product closure."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import importlib.util

import pytest

from tests.core.support import local_media_target

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (
    ContainerStreamBinding,
    FrameRate,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TrackKind,
    VideoStream,
)
from movix.core._project_codec import project_to_bytes
from movix.core import Project

from tests.ui.support.composite import video_clip


def _make_test_project_file(path: Path, *, with_clip: bool = False) -> Path:
    project = Project.create(
        name="Track UI Test",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    if with_clip:
        import os

        project.add_asset(
            asset_id="asset-s1",
            name="S1 media",
            semantic_media_target=local_media_target((path.parent / "s1.mov")),
            streams=(
                VideoStream(
                    id="stream-s1",
                    duration=Time.seconds(20),
                    frame_rate=FrameRate(30, 1),
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
            ),
        )
        editor.add_track(name="S1", kind=TrackKind.MEDIA, track_id="track-s1")
        editor.insert_clip(
            "track-s1",
            video_clip(
                "clip-s1-001",
                "asset-s1",
                "stream-s1",
                duration=Time.seconds(5),
                name="Non Empty Clip",
            ),
        )
    import os
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    context = ProjectDocumentContext(
        flavor,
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


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_semantic_timeline_add_track_undo_redo_uses_real_menu_interaction(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_test_project_file(tmp_path / "add_track.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        # Initial tracks: V1 and A1 (count = 2)
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="initial 2 tracks rendered in timeline",
            observe=timeline.track_count,
        )
        assert not session.observe().state.is_dirty

        # 1. Add Video Track via Track 0's actions menu
        timeline.add_video_track(0)
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="track count to become 3 after adding video track",
            observe=timeline.track_count,
        )
        assert session.observe().state.is_dirty
        assert session.observe().editing.history.entry_count == 1
        assert session.observe().editing.history.cursor == 1
        current_names = [t.name for t in session.observe().project.timeline.tracks]
        assert current_names == ["V1", "A1", "M1"]
        new_track = session.observe().project.timeline.tracks[-1]
        assert timeline.magnetic_button_active(
            timeline.track_index(new_track.id)
        ) is False


        # 2. Add Audio Track via Track 0's actions menu
        timeline.add_audio_track(0)
        workspace.wait_for(
            lambda: timeline.track_count() == 4,
            description="track count to become 4 after adding audio track",
            observe=timeline.track_count,
        )
        assert session.observe().editing.history.entry_count == 2
        assert session.observe().editing.history.cursor == 2
        current_names = [t.name for t in session.observe().project.timeline.tracks]
        assert current_names == ["V1", "A1", "M1", "M2"]
        new_track = session.observe().project.timeline.tracks[-1]
        assert timeline.magnetic_button_active(
            timeline.track_index(new_track.id)
        ) is False


        # 3. Undo additions
        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="track count to become 3 after undo audio add",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "A1", "M1"]

        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="track count to become 2 after undo video add",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "A1"]
        assert not session.observe().state.is_dirty

        # 4. Redo additions
        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="track count to become 3 after redo video add",
            observe=timeline.track_count,
        )
        assert session.observe().state.is_dirty

        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.track_count() == 4,
            description="track count to become 4 after redo audio add",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "A1", "M1", "M2"]

        # 5. Delete empty track (Track 1 which is A1)
        timeline.delete_track(1)
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="track count to become 3 after deleting A1",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "M1", "M2"]

        # Undo delete restores A1
        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 4,
            description="track count to become 4 after undo delete",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "A1", "M1", "M2"]
    finally:
        _dispose(window, qt_application)


def test_semantic_timeline_delete_non_empty_track_rejected_with_feedback_and_locate_content(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_test_project_file(
        tmp_path / "non_empty_track.movix",
        with_clip=True,
    )
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        # Initial: V1, A1, S1 (with a non-empty Clip on S1)
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="initial 3 tracks rendered in timeline",
            observe=timeline.track_count,
        )
        initial_history_count = session.observe().editing.history.entry_count

        # Attempt to delete S1 (the non-empty Clip lane) by its Track identity
        timeline.delete_track(timeline.track_index("track-s1"))
        qt_application.processEvents()

        # Track count must remain 3
        assert timeline.track_count() == 3
        # History must NOT change
        assert session.observe().editing.history.entry_count == initial_history_count
        # Status bar must give explicit feedback
        status_message = window.statusBar().currentMessage()
        assert "cannot be deleted" in status_message or "无法删除" in status_message

        # Content must be located: clip on S1 should be selected
        adapter = timeline.root
        assert adapter.selected_clip_id == "clip-s1-001"
    finally:
        _dispose(window, qt_application)


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _empty_audio_project(tmp_path: Path) -> Path:
    """A Project with no Tracks at all that owns one audio-only Asset.

    The formal Track Add entry has to work before any Track header exists, so
    the fixture starts from a complete ``movix.project.v0.19`` document whose
    Track list is empty and whose only Asset exposes a single Audio Stream.
    """

    import json
    import shutil

    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        tmp_path / "av_sync_preview.mp4",
    )
    with open(
        _FIXTURES / "audio_only_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = []
    data["sequence"]["main_media_track_id"] = None
    target = tmp_path / "audio_track_add.movix.json"
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def test_semantic_product_menu_audio_track_add_places_audio_end_to_end(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-016``: the formal Audio Track Add entry closes the whole loop.

    An empty Timeline has no Track header to open, so the Product > Edit entry
    is the only formal path to the first lane. The created lane is one
    ``MEDIA`` Track (``ADR-0008``) with the existing default name, it joins the
    existing Rename/Lock/Delete semantics, a locked lane rejects the placement
    with zero side effects, the Audio Element lands in one history entry,
    Program/Export consume it, and Save/Reopen preserves Track and Clip.
    """

    import json

    from movix.core._project_snapshot import create_project_semantic_snapshot
    from movix.export import ExportPresetId, build_export_plan
    from movix.program import (
        ProgramEvaluationSuccess,
        ProgramInputCorrelation,
        evaluate_full_program,
    )
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _empty_audio_project(tmp_path)
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        media = workspace.media_panel()
        session = _current_session(window)
        workspace.wait_for(
            lambda: timeline.track_count() == 0,
            description="empty Timeline renders no Track before Track Add",
            observe=timeline.track_count,
        )
        assert session.observe().project.timeline.tracks == ()
        assert not session.observe().state.is_dirty

        # 1. Product > Edit > Add Audio Track: real menu pointer activation.
        timeline.open_product_edit_menu()
        timeline.click_edit_menu_action("add_audio_track")
        timeline.dismiss_product_menu()
        workspace.wait_for(
            lambda: timeline.track_count() == 1,
            description="the Audio Track Add entry to create one lane",
            observe=timeline.track_count,
        )
        added = session.observe()
        tracks = added.project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        assert tracks[0].kind is TrackKind.MEDIA
        assert not tracks[0].locked
        assert added.editing.history.entry_count == 1
        assert added.editing.history.cursor == 1
        assert added.state.is_dirty
        track_id = tracks[0].id

        # 2. Exactly one history entry: Undo removes, Redo restores the lane.
        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 0,
            description="one Undo to remove the added Track",
            observe=timeline.track_count,
        )
        assert not session.observe().state.is_dirty
        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.track_count() == 1,
            description="one Redo to restore the added Track",
            observe=timeline.track_count,
        )

        # 3. The created lane joins the existing Track management semantics.
        timeline.rename_track(0, "Dialogue")
        workspace.wait_for(
            lambda: timeline.track_labels() == ["Dialogue"],
            description="the added Track to be renamed",
            observe=timeline.track_labels,
        )
        assert session.observe().editing.history.entry_count == 2

        # 4. A locked lane rejects the placement with zero side effects.
        asset_id = media.root.projections[0].asset_id
        timeline.toggle_track_lock(0)
        assert timeline.track_lock_active(0)
        before_rejection = session.observe()
        locked_lane = timeline.lane_global_point(0, Time.seconds(1))
        workspace.drag_media_asset_over_timeline(asset_id, locked_lane)
        locked_ghost = timeline.placement_ghost()
        assert locked_ghost["valid"] is False
        assert locked_ghost["blockerCode"] == "target_locked"
        workspace.release_media_drag_at(locked_lane)
        workspace.process_events()
        assert timeline.rendered_card_keys() == ()
        rejected = session.observe()
        assert rejected.editing.history.entry_count == (
            before_rejection.editing.history.entry_count
        )
        assert (
            rejected.state.project_revision
            == before_rejection.state.project_revision
        )
        assert rejected.project.timeline.tracks[0].items == ()
        timeline.toggle_track_lock(0)
        assert not timeline.track_lock_active(0)

        # 5. The Audio Element lands on the explicit lane in one transaction.
        before_placement = session.observe()
        workspace.media_panel().drag_asset_to(
            asset_id,
            timeline.lane_global_point(0, Time.seconds(1)),
        )
        workspace.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="the audio-only Clip to be placed on the added Track",
            observe=lambda: len(timeline.rendered_card_keys()),
        )
        placed = session.observe()
        items = placed.project.timeline.get_track(track_id).items
        assert len(items) == 1
        clip = items[0]
        assert {element.kind.value for element in clip.elements} == {"audio"}
        # The pointer lands on the exact frame under it, so the placed Audio
        # Clip starts at the hovered second within one edit frame of it.
        assert Time.seconds(1) <= clip.timeline_range.start < Time.seconds(2)
        assert placed.editing.history.entry_count == (
            before_placement.editing.history.entry_count + 1
        )
        assert placed.state.is_dirty

        # 6. Program evaluation carries the Audio Element, so the shared Export
        #    plan and Preview describe the same program audio.
        program = evaluate_full_program(
            placed.project,
            correlation=ProgramInputCorrelation(
                placed.state.session_id,
                placed.project.id,
                placed.project.sequence.id,
                placed.project.timeline.id,
                placed.state.project_revision,
                create_project_semantic_snapshot(placed.project),
            ),
        )
        assert isinstance(program, ProgramEvaluationSuccess)
        plan = build_export_plan(program, ExportPresetId.LANDSCAPE_1080P_V0_1)
        contributions = [
            contribution
            for segment in plan.segments
            for contribution in segment.audio_contributions
        ]
        assert contributions
        assert {
            str(contribution.clip_id) for contribution in contributions
        } == {clip.id}

        # 7. Save writes the lane and its Audio Clip; Reopen reads them back.
        workspace.save_current_project()
        workspace.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="the saved Project to become clean",
            observe=lambda: session.observe().state.is_dirty,
        )
        stored = json.loads(Path(project_file).read_text(encoding="utf-8"))
        stored_tracks = stored["timeline"]["tracks"]
        assert [track["name"] for track in stored_tracks] == ["Dialogue"]
        assert [track["kind"] for track in stored_tracks] == ["media"]
        assert len(stored_tracks[0]["items"]) == 1
    finally:
        _dispose(window, qt_application)

    reopened = WorkspaceWindow()
    try:
        assert reopened.open_project(project_file) is not None
        reopened.show()
        qt_application.processEvents()
        reopened_driver = WorkspaceDriver(reopened, application=qt_application)
        reopened_timeline = reopened_driver.timeline()
        reopened_driver.wait_for(
            lambda: reopened_timeline.track_count() == 1,
            description="the reopened Project to show its Track",
            observe=reopened_timeline.track_count,
        )
        reopened_state = _current_session(reopened).observe()
        assert not reopened_state.state.is_dirty
        assert reopened_state.editing.history.entry_count == 0
        reopened_items = reopened_state.project.timeline.tracks[0].items
        assert len(reopened_items) == 1
        assert {
            element.kind.value for element in reopened_items[0].elements
        } == {"audio"}
    finally:
        _dispose(reopened, qt_application)
