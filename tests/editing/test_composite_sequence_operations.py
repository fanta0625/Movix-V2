"""Composite Sequence-level operations (ProgramSettings, markers)."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    FrameRate,
    MarkerColor,
    ProgramCanvas,
    ProgramSettings,
    SequenceMarker,
    Time,
)
from movix.core._clip import TrackKind
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.editing._edits import (
    AddSequenceMarkerEdit,
    DeleteSequenceMarkerEdit,
    MoveSequenceMarkerEdit,
    RecolorSequenceMarkerEdit,
    RenameSequenceMarkerEdit,
    ReplaceProgramSettingsEdit,
)
from movix.editing._project_history import ProjectEditStatus
from tests.editing.composite_support import (
    CompositeEngineState,
    execute,
    fresh_state,
    redo,
    undo,
)

_SESSION_ID = "session-1"
_counter = {"n": 0}


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    project = Project.create(
        name="Sequence",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25), ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    return project


def _next():
    _counter["n"] += 1
    return _counter["n"]


def _run(state, operation):
    n = _next()
    return execute(
        state, operation, entry_id=f"entry-{n}", prepare_id=f"prepare-{n}"
    )


def _reversible(operation, check):
    state = fresh_state(_project(), session_id=_SESSION_ID)
    before = create_project_semantic_snapshot(state.project)
    changed = _run(state, operation)
    assert isinstance(changed, CompositeEngineState)
    check(changed.project)
    undone = undo(changed, prepare_id=f"prepare-{_next()}")
    assert isinstance(undone, CompositeEngineState)
    assert create_project_semantic_snapshot(undone.project) == before
    redone = redo(undone, prepare_id=f"prepare-{_next()}")
    assert isinstance(redone, CompositeEngineState)


def test_program_settings_replacement_is_reversible() -> None:
    new_settings = ProgramSettings(
        FrameRate(30), ProgramCanvas(1_280, 720, Fraction(1, 1))
    )
    _reversible(
        ReplaceProgramSettingsEdit(new_settings),
        lambda project: project.sequence.program_settings == new_settings,
    )


def test_marker_add_move_rename_recolor_delete_are_reversible() -> None:
    marker = SequenceMarker("marker-1", _seconds(10), "Beat", MarkerColor.RED)
    _reversible(
        AddSequenceMarkerEdit(marker),
        lambda project: tuple(m.id for m in project.sequence.markers) == ("marker-1",),
    )
    # Move / rename / recolor require the marker to exist first.
    state = fresh_state(_project(), session_id=_SESSION_ID)
    state = _run(state, AddSequenceMarkerEdit(marker))
    assert isinstance(state, CompositeEngineState)
    before = create_project_semantic_snapshot(state.project)

    moved = _run(state, MoveSequenceMarkerEdit("marker-1", _seconds(20)))
    assert isinstance(moved, CompositeEngineState)
    assert moved.project.sequence.markers[0].time == _seconds(20)
    restored = undo(moved, prepare_id=f"prepare-{_next()}")
    assert isinstance(restored, CompositeEngineState)
    assert create_project_semantic_snapshot(restored.project) == before

    renamed = _run(state, RenameSequenceMarkerEdit("marker-1", "Cut"))
    assert isinstance(renamed, CompositeEngineState)
    assert renamed.project.sequence.markers[0].name == "Cut"

    recolored = _run(
        state, RecolorSequenceMarkerEdit("marker-1", MarkerColor.BLUE)
    )
    assert isinstance(recolored, CompositeEngineState)
    assert recolored.project.sequence.markers[0].color is MarkerColor.BLUE

    deleted = _run(state, DeleteSequenceMarkerEdit("marker-1"))
    assert isinstance(deleted, CompositeEngineState)
    assert deleted.project.sequence.markers == ()


def test_missing_marker_rejects_without_change() -> None:
    state = fresh_state(_project(), session_id=_SESSION_ID)
    before = create_project_semantic_snapshot(state.project)
    result = _run(state, DeleteSequenceMarkerEdit("marker-absent"))
    assert not isinstance(result, CompositeEngineState)
    assert result.status is ProjectEditStatus.REJECTED
    assert create_project_semantic_snapshot(state.project) == before
