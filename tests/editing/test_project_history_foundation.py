from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from enum import Enum
from fractions import Fraction
from io import IOBase
from threading import Thread

import pytest

import movix.editing as editing
from movix.core import FrameRate, Time, TimeRange, TrackKind
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._target_project import _TargetProject
from movix.editing._project_history import (
    PreparedProjectCommit,
    ProgramSettingsChange,
    ProjectChangeSet,
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectHistoryEntry,
    ProjectHistoryState,
    ProjectMutationOrigin,
    ProjectMutationTransaction,
    TimelineGraphChange,
    TimelineGraphParticipantState,
    TimelineTrackOrderChange,
)
from movix.editing._snapshots import (
    ClipSnapshot,
    FrozenJSONDict,
    PlacedClipSnapshot,
    TrackSnapshot,
    freeze_json,
    thaw_json,
)


def make_settings(*, width: int = 1_920) -> ProgramSettings:
    return ProgramSettings(
        edit_rate=FrameRate(30, 1),
        canvas=ProgramCanvas(width, 1_080, Fraction(1, 1)),
    )


def make_candidate() -> _TargetProject:
    return _TargetProject.create(
        name="Project",
        sequence_name="Program",
        timeline_name="Timeline",
        program_settings=make_settings(),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )


def make_clip(
    *,
    start: int = 0,
    clip_id: str = "clip-1",
    track_id: str = "track-v1",
) -> PlacedClipSnapshot:
    metadata = freeze_json({})
    assert isinstance(metadata, FrozenJSONDict)
    return PlacedClipSnapshot(
        track_id=track_id,
        clip=ClipSnapshot(
            clip_id=clip_id,
            clip_type="text",
            name="Title",
            metadata=metadata,
            timeline_range=TimeRange(Time.seconds(start), Time.seconds(1)),
            text="Title",
        ),
    )


def make_timeline_change() -> TimelineGraphChange:
    return TimelineGraphChange(
        before=TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=(make_clip(start=0),),
        ),
        after=TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=(make_clip(start=1),),
        ),
    )


def make_settings_change(
    *,
    before_width: int = 1_920,
    after_width: int = 1_280,
) -> ProgramSettingsChange:
    return ProgramSettingsChange(
        sequence_id="sequence-1",
        before=make_settings(width=before_width),
        after=make_settings(width=after_width),
    )


def make_entry(
    index: int,
    *,
    change_set: ProjectChangeSet | None = None,
    graph_id: str | None = "timeline-1",
    from_revision: int | None = None,
) -> ProjectHistoryEntry:
    changes = change_set or ProjectChangeSet((make_timeline_change(),))
    revision = index - 1 if from_revision is None else from_revision
    return ProjectHistoryEntry(
        entry_id=f"entry-{index}",
        transaction_id=f"transaction-{index}",
        name=f"Edit {index}",
        impact_summary=("timeline",),
        origin=ProjectMutationOrigin.MANUAL,
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id=graph_id,
        change_set=changes,
        committed_from_revision=revision,
        committed_to_revision=revision + 1,
    )


def make_history(
    *,
    entries: tuple[ProjectHistoryEntry, ...] = (),
    cursor: int = 0,
) -> ProjectHistoryState:
    return ProjectHistoryState(
        session_id="session-1",
        project_id="project-1",
        sequence_id="sequence-1",
        entries=entries,
        cursor=cursor,
    )


def make_non_sequence_collection(kind: str) -> object:
    if kind == "set":
        return set()
    if kind == "mapping":
        return {}
    if kind == "generator":
        return (item for item in ())
    raise AssertionError(f"unknown collection kind: {kind}")


def test_history_state_validates_entries_and_cursor_range() -> None:
    entry = make_entry(1)
    state = make_history(entries=(entry,), cursor=1)

    assert state.can_undo
    assert not state.can_redo
    assert not hasattr(state, "__dict__")
    with pytest.raises(FrozenInstanceError):
        state.cursor = 0  # type: ignore[misc]
    with pytest.raises(ValueError, match="cursor"):
        make_history(entries=(entry,), cursor=2)
    with pytest.raises(ValueError, match="non-bool"):
        make_history(entries=(entry,), cursor=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="History entries must match"):
        ProjectHistoryState(
            session_id="session-1",
            project_id="other-project",
            sequence_id="sequence-1",
            entries=(entry,),
            cursor=1,
        )


@pytest.mark.parametrize(
    "boundary",
    (
        "clips",
        "links",
        "tracks",
        "application_order",
        "transaction_impact_summary",
        "entry_impact_summary",
        "entries",
    ),
)
@pytest.mark.parametrize("collection_kind", ("set", "mapping", "generator"))
def test_ordered_history_boundaries_reject_non_sequence_collections(
    boundary: str,
    collection_kind: str,
) -> None:
    value = make_non_sequence_collection(collection_kind)

    with pytest.raises(TypeError, match="ordered non-string Sequence"):
        if boundary == "clips":
            TimelineGraphParticipantState(
                timeline_id="timeline-1",
                clips=value,  # type: ignore[arg-type]
            )
        elif boundary == "links":
            TimelineGraphParticipantState(
                timeline_id="timeline-1",
                links=value,  # type: ignore[arg-type]
            )
        elif boundary == "tracks":
            TimelineGraphParticipantState(
                timeline_id="timeline-1",
                tracks=value,  # type: ignore[arg-type]
            )
        elif boundary == "application_order":
            ProjectChangeSet(value)  # type: ignore[arg-type]
        elif boundary == "transaction_impact_summary":
            ProjectMutationTransaction(
                session_id="session-1",
                project_id="project-1",
                sequence_id="sequence-1",
                graph_id="timeline-1",
                expected_project_revision=0,
                transaction_id="transaction-1",
                name="Timeline",
                impact_summary=value,  # type: ignore[arg-type]
                origin=ProjectMutationOrigin.MANUAL,
                changes=ProjectChangeSet((make_timeline_change(),)),
            )
        elif boundary == "entry_impact_summary":
            replace(make_entry(1), impact_summary=value)  # type: ignore[arg-type]
        elif boundary == "entries":
            ProjectHistoryState(
                session_id="session-1",
                project_id="project-1",
                sequence_id="sequence-1",
                entries=value,  # type: ignore[arg-type]
            )
        else:
            raise AssertionError(f"unknown boundary: {boundary}")


def test_ordered_list_inputs_preserve_domain_order_and_declared_canonicalization() -> None:
    timeline_change = make_timeline_change()
    settings_change = make_settings_change()
    changes = ProjectChangeSet([timeline_change, settings_change])
    transaction = ProjectMutationTransaction(
        session_id="session-1",
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id="timeline-1",
        expected_project_revision=0,
        transaction_id="transaction-1",
        name="Timeline and settings",
        impact_summary=["timeline", "settings"],  # type: ignore[arg-type]
        origin=ProjectMutationOrigin.MANUAL,
        changes=changes,
    )
    first_entry = replace(make_entry(1), impact_summary=["first", "second"])  # type: ignore[arg-type]
    second_entry = make_entry(2)
    history = ProjectHistoryState(
        session_id="session-1",
        project_id="project-1",
        sequence_id="sequence-1",
        entries=[first_entry, second_entry],
        cursor=2,
    )
    later_clip = make_clip(start=1, clip_id="clip-2", track_id="track-v2")
    earlier_clip = make_clip(start=0, clip_id="clip-1", track_id="track-v1")
    participants = TimelineGraphParticipantState(
        timeline_id="timeline-1",
        clips=[later_clip, earlier_clip],
    )

    assert changes.application_order == (timeline_change, settings_change)
    assert transaction.impact_summary == ("timeline", "settings")
    assert first_entry.impact_summary == ("first", "second")
    assert history.entries == (first_entry, second_entry)
    assert participants.clips == (earlier_clip, later_clip)


def test_track_participants_are_precise_immutable_graph_data() -> None:
    metadata = freeze_json({"movix.track": {"role": "main"}})
    assert isinstance(metadata, FrozenJSONDict)
    first = TrackSnapshot(
        track_id="track-v1",
        index=2,
        name="V1",
        kind=TrackKind.VIDEO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=("clip-1",),
    )
    second = TrackSnapshot(
        track_id="track-a1",
        index=0,
        name="A1",
        kind=TrackKind.AUDIO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=(),
    )
    participant = TimelineGraphParticipantState(
        timeline_id="timeline-1",
        clips=(make_clip(clip_id="clip-1", track_id="track-v1"),),
        tracks=(first, second),
    )

    assert participant.tracks == (second, first)
    with pytest.raises(ValueError, match="membership"):
        TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=(make_clip(clip_id="clip-1", track_id="track-v1"),),
            tracks=(replace(first, item_ids=()),),
        )


def test_track_order_change_has_full_order_without_clip_participants() -> None:
    metadata = freeze_json({"movix.track": {"role": "main"}})
    assert isinstance(metadata, FrozenJSONDict)
    video_one = TrackSnapshot(
        track_id="track-v1",
        index=0,
        name="V1",
        kind=TrackKind.VIDEO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=("clip-v1",),
    )
    audio_one = TrackSnapshot(
        track_id="track-a1",
        index=1,
        name="A1",
        kind=TrackKind.AUDIO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=("clip-a1",),
    )
    video_two = TrackSnapshot(
        track_id="track-v2",
        index=2,
        name="V2",
        kind=TrackKind.VIDEO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=(),
    )
    audio_two = TrackSnapshot(
        track_id="track-a2",
        index=3,
        name="A2",
        kind=TrackKind.AUDIO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=(),
    )
    before = (video_one, audio_one, video_two, audio_two)
    after = (
        replace(video_two, index=0),
        audio_one,
        replace(video_one, index=2),
        audio_two,
    )

    change = TimelineTrackOrderChange(
        timeline_id="timeline-1",
        before=before,
        after=after,
    )

    assert change.before == before
    assert change.after == after
    assert change.canonical_target == ("timeline_track_order", "timeline-1")
    assert not change.is_no_op
    assert not hasattr(change, "clips")
    assert not hasattr(change, "links")
    assert ProjectChangeSet((change,)).application_order == (change,)

    no_op = TimelineTrackOrderChange(
        timeline_id="timeline-1",
        before=before,
        after=before,
    )
    assert no_op.is_no_op
    assert ProjectChangeSet((no_op,)).is_no_op

    with pytest.raises(ValueError, match="index/order"):
        TimelineTrackOrderChange(
            timeline_id="timeline-1",
            before=before,
            after=(
                replace(video_two, index=0, name="Renamed"),
                audio_one,
                replace(video_one, index=2),
                audio_two,
            ),
        )

    with pytest.raises(ValueError, match="one TrackKind"):
        TimelineTrackOrderChange(
            timeline_id="timeline-1",
            before=before,
            after=(
                replace(video_two, index=0),
                replace(audio_two, index=1),
                replace(video_one, index=2),
                replace(audio_one, index=3),
            ),
        )

    subtitle_one = TrackSnapshot(
        track_id="track-s1",
        index=4,
        name="S1",
        kind=TrackKind.SUBTITLE,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=("clip-s1",),
    )
    subtitle_two = TrackSnapshot(
        track_id="track-s2",
        index=5,
        name="S2",
        kind=TrackKind.SUBTITLE,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=(),
    )
    extended_before = (*before, subtitle_one, subtitle_two)
    with pytest.raises(ValueError, match="one TrackKind"):
        TimelineTrackOrderChange(
            timeline_id="timeline-1",
            before=extended_before,
            after=(
                replace(video_two, index=0),
                audio_one,
                replace(video_one, index=2),
                audio_two,
                replace(subtitle_two, index=4),
                replace(subtitle_one, index=5),
            ),
        )
    with pytest.raises(ValueError, match="kind slots"):
        TimelineTrackOrderChange(
            timeline_id="timeline-1",
            before=before,
            after=(
                replace(audio_one, index=0),
                replace(video_one, index=1),
                video_two,
                audio_two,
            ),
        )


def test_track_graph_changes_are_closed_to_track_configuration() -> None:
    metadata = freeze_json({"movix.track": {"role": "main"}})
    changed_metadata = freeze_json({"movix.track": {"role": "alt"}})
    assert isinstance(metadata, FrozenJSONDict)
    assert isinstance(changed_metadata, FrozenJSONDict)
    video = TrackSnapshot(
        track_id="track-v1",
        index=0,
        name="V1",
        kind=TrackKind.VIDEO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=(),
    )
    audio = TrackSnapshot(
        track_id="track-a1",
        index=1,
        name="A1",
        kind=TrackKind.AUDIO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=(),
    )

    def participant(
        tracks: tuple[TrackSnapshot, ...],
        clips: tuple[PlacedClipSnapshot, ...] = (),
    ) -> TimelineGraphParticipantState:
        return TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=clips,
            tracks=tracks,
        )

    valid = TimelineGraphChange(
        before=participant((video, audio)),
        after=participant((replace(video, name="Primary V"), audio)),
    )
    assert valid.after.tracks[0].name == "Primary V"

    lock_change = TimelineGraphChange(
        before=participant((video, audio)),
        after=participant(
            (replace(video, locked=True, sync_locked=False), audio)
        ),
    )
    assert lock_change.after.tracks[0].locked is True
    assert lock_change.after.tracks[0].sync_locked is False

    extra = TrackSnapshot(
        track_id="track-v2",
        index=2,
        name="V2",
        kind=TrackKind.VIDEO,
        locked=False,
        sync_locked=True,
        metadata=metadata,
        item_ids=(),
    )
    membership_before = replace(video, item_ids=("clip-1",))
    membership_after = replace(video, item_ids=("clip-2",))
    invalid_changes = (
        ("add", participant((video, audio)), participant((video, audio, extra))),
        ("remove", participant((video, audio)), participant((video,))),
        (
            "reorder",
            participant((video, audio)),
            participant((replace(video, index=1), replace(audio, index=0))),
        ),
        (
            "kind",
            participant((video, audio)),
            participant((replace(video, kind=TrackKind.AUDIO), audio)),
        ),
        (
            "metadata",
            participant((video, audio)),
            participant((replace(video, metadata=changed_metadata), audio)),
        ),
        (
            "item membership",
            participant(
                (membership_before,),
                (make_clip(clip_id="clip-1", track_id="track-v1"),),
            ),
            participant(
                (membership_after,),
                (make_clip(clip_id="clip-2", track_id="track-v1"),),
            ),
        ),
    )

    for label, before, after in invalid_changes:
        with pytest.raises(ValueError, match="Track"):
            TimelineGraphChange(before=before, after=after)


def test_history_undo_redo_are_pure_cursor_transitions() -> None:
    state = make_history(entries=(make_entry(1), make_entry(2)), cursor=2)

    undone = state.after_undo()
    redone = undone.after_redo()

    assert state.cursor == 2
    assert undone.cursor == 1
    assert undone.entries == state.entries
    assert redone == state
    with pytest.raises(ValueError, match="nothing_to_undo"):
        make_history().after_undo()
    with pytest.raises(ValueError, match="nothing_to_redo"):
        state.after_redo()


def test_new_entry_truncates_redo_branch_without_mutating_base_state() -> None:
    original = make_history(entries=(make_entry(1), make_entry(2)), cursor=1)
    branch_entry = make_entry(3, from_revision=3)

    branched = original.append(branch_entry)

    assert tuple(entry.entry_id for entry in original.entries) == ("entry-1", "entry-2")
    assert original.cursor == 1
    assert tuple(entry.entry_id for entry in branched.entries) == ("entry-1", "entry-3")
    assert branched.cursor == 2
    assert not branched.can_redo


def test_no_op_changes_are_normalized_without_history_progress() -> None:
    settings = make_settings()
    change_set = ProjectChangeSet(
        (
            ProgramSettingsChange(
                sequence_id="sequence-1",
                before=settings,
                after=settings,
            ),
        )
    )
    transaction = ProjectMutationTransaction(
        session_id="session-1",
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id=None,
        expected_project_revision=0,
        transaction_id="transaction-no-op",
        name="Same canvas",
        impact_summary=("settings",),
        origin=ProjectMutationOrigin.MANUAL,
        changes=change_set,
    )
    state = make_history()

    assert change_set.is_no_op
    assert transaction.is_no_op
    assert state == make_history()
    with pytest.raises(ValueError, match="no-op"):
        make_entry(1, change_set=change_set, graph_id=None)


def test_consecutive_changes_fold_to_exact_before_after_and_can_cancel_to_no_op() -> None:
    first = make_settings_change(before_width=1_920, after_width=1_280)
    second = make_settings_change(before_width=1_280, after_width=1_920)

    normalized = ProjectChangeSet((first, second))

    assert normalized.is_no_op
    assert normalized.application_order == ()
    assert normalized.canonical_changes == ()

    discontinuous = make_settings_change(before_width=720, after_width=640)
    with pytest.raises(ValueError, match="continuous"):
        ProjectChangeSet((first, discontinuous))


def test_closed_changes_keep_timeline_and_settings_as_typed_pure_data() -> None:
    timeline_change = make_timeline_change()
    settings_change = make_settings_change()

    assert isinstance(timeline_change.before, TimelineGraphParticipantState)
    assert isinstance(settings_change.before, ProgramSettings)
    assert settings_change.before.__class__ is ProgramSettings
    assert timeline_change.timeline_id == "timeline-1"
    assert not timeline_change.is_no_op
    assert not settings_change.is_no_op
    assert tuple(field.name for field in fields(TimelineGraphChange)) == (
        "before",
        "after",
    )
    assert tuple(field.name for field in fields(ProgramSettingsChange)) == (
        "sequence_id",
        "before",
        "after",
    )


def test_canonical_representation_does_not_replace_domain_application_order() -> None:
    timeline_change = make_timeline_change()
    settings_change = make_settings_change()
    changes = ProjectChangeSet((timeline_change, settings_change))

    assert changes.application_order == (timeline_change, settings_change)
    assert changes.canonical_changes == (settings_change, timeline_change)

    reversed_dependency = ProjectChangeSet((settings_change, timeline_change))
    assert reversed_dependency.application_order == (settings_change, timeline_change)
    assert reversed_dependency.canonical_changes == changes.canonical_changes

    entry = make_entry(1, change_set=changes)
    assert entry.changes == (settings_change, timeline_change)
    assert entry.changes_in_application_order == (timeline_change, settings_change)


def test_transaction_and_entry_require_exact_change_correlation() -> None:
    changes = ProjectChangeSet((make_timeline_change(), make_settings_change()))
    transaction = ProjectMutationTransaction(
        session_id="session-1",
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id="timeline-1",
        expected_project_revision=4,
        transaction_id="transaction-1",
        name="Timeline and canvas",
        impact_summary=("timeline", "settings"),
        origin=ProjectMutationOrigin.MANUAL,
        changes=changes,
    )

    assert transaction.expected_project_revision == 4
    assert transaction.impact_summary == ("timeline", "settings")
    with pytest.raises(ValueError, match="correlated graph"):
        ProjectMutationTransaction(
            session_id="session-1",
            project_id="project-1",
            sequence_id="sequence-1",
            graph_id="other-timeline",
            expected_project_revision=4,
            transaction_id="transaction-2",
            name="Wrong graph",
            impact_summary=(),
            origin=ProjectMutationOrigin.MANUAL,
            changes=changes,
        )
    with pytest.raises(ValueError, match="correlated Sequence"):
        ProjectMutationTransaction(
            session_id="session-1",
            project_id="project-1",
            sequence_id="other-sequence",
            graph_id="timeline-1",
            expected_project_revision=4,
            transaction_id="transaction-3",
            name="Wrong sequence",
            impact_summary=(),
            origin=ProjectMutationOrigin.MANUAL,
            changes=changes,
        )


def test_prepared_commit_binds_exact_base_and_single_use_identity_data() -> None:
    next_history = make_history().append(make_entry(1))
    candidate = make_candidate()
    prepared = PreparedProjectCommit(
        session_id="session-1",
        base_state_id="state-7",
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id="timeline-1",
        expected_project_revision=7,
        prepare_id="prepare-1",
        transaction_id="transaction-1",
        next_candidate=candidate,
        next_candidate_snapshot=create_project_semantic_snapshot(candidate),
        next_project_revision=8,
        next_history=next_history,
    )

    assert prepared.acceptance_key == (
        "session-1",
        "state-7",
        "project-1",
        7,
        "prepare-1",
    )
    assert prepared.next_history is next_history
    assert not hasattr(prepared, "consume")
    assert "consumed" not in {field.name for field in fields(prepared)}
    other_candidate = make_candidate()
    other_prepare = PreparedProjectCommit(
        session_id="session-1",
        base_state_id="state-7",
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id="timeline-1",
        expected_project_revision=7,
        prepare_id="prepare-2",
        transaction_id="transaction-1",
        next_candidate=other_candidate,
        next_candidate_snapshot=create_project_semantic_snapshot(other_candidate),
        next_project_revision=8,
        next_history=next_history,
    )
    assert other_prepare.acceptance_key != prepared.acceptance_key


def test_prepared_commit_rejects_revision_and_history_correlation_mismatch() -> None:
    history = make_history()
    candidate = make_candidate()
    with pytest.raises(ValueError, match="advance"):
        PreparedProjectCommit(
            session_id="session-1",
            base_state_id="state-1",
            project_id="project-1",
            sequence_id="sequence-1",
            graph_id=None,
            expected_project_revision=1,
            prepare_id="prepare-1",
            transaction_id="transaction-1",
            next_candidate=candidate,
            next_candidate_snapshot=create_project_semantic_snapshot(candidate),
            next_project_revision=3,
            next_history=history,
        )
    with pytest.raises(ValueError, match="exact commit correlation"):
        other_candidate = make_candidate()
        PreparedProjectCommit(
            session_id="other-session",
            base_state_id="state-1",
            project_id="project-1",
            sequence_id="sequence-1",
            graph_id=None,
            expected_project_revision=1,
            prepare_id="prepare-1",
            transaction_id="transaction-1",
            next_candidate=other_candidate,
            next_candidate_snapshot=create_project_semantic_snapshot(other_candidate),
            next_project_revision=2,
            next_history=history,
        )


def test_prepared_commit_rejects_snapshot_that_does_not_match_candidate() -> None:
    candidate = make_candidate()
    other = make_candidate()
    other._replace_program_settings(make_settings(width=640))
    with pytest.raises(ValueError, match="must match the prepared target Project"):
        PreparedProjectCommit(
            session_id="session-1",
            base_state_id="state-1",
            project_id="project-1",
            sequence_id="sequence-1",
            graph_id="timeline-1",
            expected_project_revision=0,
            prepare_id="prepare-1",
            transaction_id="transaction-1",
            next_candidate=candidate,
            next_candidate_snapshot=create_project_semantic_snapshot(other),
            next_project_revision=1,
            next_history=make_history(),
        )


def test_result_and_error_are_closed_typed_values() -> None:
    error = ProjectEditingError.from_details(
        ProjectEditingErrorCode.TARGET_STALE,
        "Target is stale",
        {"target_id": "timeline-1"},
    )
    rejected = ProjectEditResult(
        status=ProjectEditStatus.REJECTED,
        transaction_id="transaction-1",
        error=error,
    )
    no_op = ProjectEditResult(
        status=ProjectEditStatus.NO_OP,
        transaction_id="transaction-2",
    )

    assert rejected.error == error
    assert no_op.error is None
    with pytest.raises(ValueError, match="requires an error"):
        ProjectEditResult(status=ProjectEditStatus.REJECTED)
    with pytest.raises(ValueError, match="requires entry_id"):
        ProjectEditResult(status=ProjectEditStatus.COMMITTED)


@pytest.mark.parametrize(
    "details",
    (
        {"value": float("nan")},
        {"nested_list": [float("inf")]},
        {"nested_mapping": {"value": float("-inf")}},
    ),
)
def test_project_editing_error_rejects_non_finite_details_recursively(
    details: dict[str, object],
) -> None:
    with pytest.raises(ValueError, match="finite"):
        ProjectEditingError.from_details(
            ProjectEditingErrorCode.TRANSACTION_FAILED,
            "Invalid details",
            details,
        )


def test_project_editing_error_accepts_finite_float_details() -> None:
    details = {
        "zero": 0.0,
        "positive": 1.25,
        "nested": [{"negative": -2.5}],
    }

    error = ProjectEditingError.from_details(
        ProjectEditingErrorCode.TRANSACTION_FAILED,
        "Finite details",
        details,
    )

    assert thaw_json(error.details) == details


def _walk_pure_data(value: object, seen: set[int]) -> None:
    if value is None or isinstance(value, (bool, int, float, str, Enum, Fraction)):
        return
    marker = id(value)
    if marker in seen:
        return
    seen.add(marker)
    assert not callable(value)
    assert not isinstance(value, (IOBase, Thread))
    assert not type(value).__module__.startswith(("PySide6", "av"))
    if isinstance(value, tuple):
        for item in value:
            _walk_pure_data(item, seen)
        return
    assert is_dataclass(value)
    assert not hasattr(value, "__dict__")
    for field in fields(value):
        _walk_pure_data(getattr(value, field.name), seen)


def test_foundation_values_contain_no_callbacks_qt_objects_or_platform_resources() -> None:
    changes = ProjectChangeSet((make_timeline_change(), make_settings_change()))
    transaction = ProjectMutationTransaction(
        session_id="session-1",
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id="timeline-1",
        expected_project_revision=0,
        transaction_id="transaction-1",
        name="Composite",
        impact_summary=("timeline", "settings"),
        origin=ProjectMutationOrigin.MANUAL,
        changes=changes,
    )
    _walk_pure_data(transaction, set())


def test_foundation_defines_no_published_project_or_history_owner() -> None:
    import movix.editing._project_history as foundation

    assert not hasattr(foundation, "ProjectEditSession")
    assert not hasattr(foundation, "PublishedProjectState")
    assert not hasattr(PreparedProjectCommit, "commit")
    assert len(editing.__all__) == 31
    assert len(editing.__all__) == len(set(editing.__all__))
    for name in (
        "ProjectHistoryEntry",
        "ProjectHistoryState",
        "PreparedProjectCommit",
        "TimelineGraphChange",
        "ProgramSettingsChange",
    ):
        assert name not in editing.__all__
        assert not hasattr(editing, name)
