"""Real Undo/Redo for composite Clip operations (``OPEN-087``).

These tests drive composite operations through the **same** history engine as
the v0.4 graph (``movix.editing._project_history_engine``): one transaction ->
one ``ProjectHistoryEntry`` -> one revision advance -> exact Undo/Redo replay.
The production owner of lifecycle / saved baseline / dirty / revision is the app
``ProjectSession``; this module exercises the editing transactions and history
directly.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ContainerStreamBinding,
    StreamKind,
    AudioStream,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._clip import TrackKind, ElementKind
from movix.core._placement import PlacementComponent
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.editing._edits import (
    AppendClipsEdit,
    DetachClipEdit,
    PlaceClipsEdit,
)
from movix.editing._project_history import (
    ProjectChangeSet,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectEditingErrorCode,
    ProjectHistoryState,
    ProjectMutationTransaction,
)
from movix.editing._project_history_engine import prepare_project_execute
from movix.editing.project_history import ProjectMutationOrigin
from tests.core.support import (
    local_media_target,
    video_baseline_for,
)
from tests.editing.composite_support import execute, fresh_state, redo, undo

_EDIT_RATE = FrameRate(25)
_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)
_A2_OFFSET = Time.seconds(Fraction(5, 2))

_SESSION_ID = "session-1"


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    project = Project.create(
        name="History",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_VIDEO_OFFSET,
            frame_rate=_EDIT_RATE,
            container_stream_index=0,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_VIDEO_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                48000,
                presentation_offset=_A1_OFFSET,
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                48000,
                presentation_offset=_A2_OFFSET,
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-1")
    editor.add_track(track_id="track-2", name="M2", kind=TrackKind.MEDIA)
    return project


def _video(element_id="element-v", *, duration=4, asset_start=1) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "stream-v",
        ElementKind.VIDEO,
        TimeRange(_seconds(asset_start), _seconds(duration)),
        presentation_offset=_VIDEO_OFFSET,
        stream_duration=Time.seconds(20),
    )


def _audio(element_id, stream_id, offset, *, asset_start=3, duration=4):
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        ElementKind.AUDIO,
        TimeRange(_seconds(asset_start), _seconds(duration)),
        presentation_offset=offset,
        stream_duration=Time.seconds(20),
    )


def _state_with_multielement_clip():
    state = fresh_state(_project(), session_id=_SESSION_ID)
    next_state = execute(
        state,
        PlaceClipsEdit(
            components=(
                _video("element-v"),
                _audio("element-a1", "stream-a1", _A1_OFFSET),
                _audio("element-a2", "stream-a2", _A2_OFFSET),
            ),
            clip_id="clip-1",
            name="Shot",
            track_id="track-1",
            at=_seconds(100),
        ),
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    return state, next_state


def test_append_is_one_history_entry_with_exact_undo_redo() -> None:
    base, placed = _state_with_multielement_clip()
    assert isinstance(placed, type(base))

    appended = execute(
        placed,
        AppendClipsEdit(
            components=(_video("element-v2"),),
            clip_id="clip-2",
            name="Append",
            track_id="track-1",
        ),
        entry_id="entry-2",
        prepare_id="prepare-2",
    )
    assert appended.revision == 2
    assert len(appended.history.entries) == 2
    appended_snapshot = create_project_semantic_snapshot(appended.project)

    undone = undo(appended, prepare_id="prepare-3")
    assert isinstance(undone, type(base))
    assert undone.revision == 3
    assert create_project_semantic_snapshot(undone.project) == (
        create_project_semantic_snapshot(placed.project)
    )
    assert undone.history.cursor == 1

    redone = redo(undone, prepare_id="prepare-4")
    assert redone.revision == 4
    assert create_project_semantic_snapshot(redone.project) == appended_snapshot


def test_detach_undo_restores_tracks_and_identity_exactly() -> None:
    base, placed = _state_with_multielement_clip()
    placed_snapshot = create_project_semantic_snapshot(placed.project)

    detached = execute(
        placed,
        DetachClipEdit(
            clip_id="clip-1",
            element_ids=("element-a2",),
            new_clip_ids=("clip-detached",),
            new_track_ids=("track-detached",),
        ),
        entry_id="entry-2",
        prepare_id="prepare-2",
    )
    assert {track.id for track in detached.project.timeline.tracks} == {
        "track-1",
        "track-2",
        "track-detached",
    }
    assert {clip.id for clip in detached.project.timeline.clips} == {
        "clip-1",
        "clip-detached",
    }
    after_snapshot = create_project_semantic_snapshot(detached.project)

    undone = undo(detached, prepare_id="prepare-3")
    assert create_project_semantic_snapshot(undone.project) == placed_snapshot
    assert [clip.id for clip in undone.project.timeline.clips] == ["clip-1"]

    redone = redo(undone, prepare_id="prepare-4")
    assert create_project_semantic_snapshot(redone.project) == after_snapshot


def test_no_op_transaction_is_not_recorded() -> None:
    base = _project()
    transaction = ProjectMutationTransaction(
        session_id=_SESSION_ID,
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id=None,
        expected_project_revision=0,
        transaction_id="transaction-noop",
        name="No Op",
        impact_summary=(),
        origin=ProjectMutationOrigin.MANUAL,
        changes=ProjectChangeSet(()),
    )
    result = prepare_project_execute(
        candidate=base,
        history=ProjectHistoryState(
            session_id=_SESSION_ID,
            project_id="project-1",
            sequence_id="sequence-1",
        ),
        project_revision=0,
        session_id=_SESSION_ID,
        base_state_id="state-0",
        transaction=transaction,
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    assert isinstance(result, ProjectEditResult)
    assert result.status is ProjectEditStatus.NO_OP


def test_stale_revision_is_rejected_without_history() -> None:
    state = fresh_state(_project(), session_id=_SESSION_ID)
    transaction = _append_transaction(state.project, expected_revision=0)
    rejected = prepare_project_execute(
        candidate=state.project,
        history=state.history,
        project_revision=7,
        session_id=_SESSION_ID,
        base_state_id="state-7",
        transaction=transaction,
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    assert isinstance(rejected, ProjectEditResult)
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert state.history.entries == ()


def _append_transaction(project, *, expected_revision):
    from movix.editing._edits import build_transaction

    return build_transaction(
        project=project,
        session_id=_SESSION_ID,
        expected_project_revision=expected_revision,
        operation=AppendClipsEdit(
            components=(_video("element-v9"),),
            clip_id="clip-9",
            name="Append",
            track_id="track-1",
        ),
    )


def test_mutation_conflict_leaves_history_untouched() -> None:
    state = fresh_state(_project(), session_id=_SESSION_ID)
    advanced = execute(
        state,
        AppendClipsEdit(
            components=(_video("element-v1"),),
            clip_id="clip-1",
            name="Append",
            track_id="track-1",
        ),
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    # Same expected revision, but the declared before-Timeline is a different
    # graph, so the whole candidate is rejected without touching history.
    stale = _append_transaction(
        _project(), expected_revision=advanced.revision
    )
    rejected = prepare_project_execute(
        candidate=advanced.project,
        history=advanced.history,
        project_revision=advanced.revision,
        session_id=_SESSION_ID,
        base_state_id=f"state-{advanced.revision}",
        transaction=stale,
        entry_id="entry-2",
        prepare_id="prepare-2",
    )
    assert isinstance(rejected, ProjectEditResult)
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.MUTATION_CONFLICT
    assert len(advanced.history.entries) == 1


def test_undo_redo_bounds_are_typed() -> None:
    state = fresh_state(_project(), session_id=_SESSION_ID)
    result = undo(state, prepare_id="prepare-1")
    assert isinstance(result, ProjectEditResult)
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.NOTHING_TO_UNDO
    result = redo(state, prepare_id="prepare-2")
    assert isinstance(result, ProjectEditResult)
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.NOTHING_TO_REDO
