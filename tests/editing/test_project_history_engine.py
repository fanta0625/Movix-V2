from __future__ import annotations

from dataclasses import fields, replace
from fractions import Fraction

import pytest

import movix.editing as editing
import movix.editing._project_history_engine as engine
from movix.core import (
    AudioStream,
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
    Track,
    TrackKind,
    VideoStream,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._target_project import _TargetProject
from movix.editing._project_history import (
    PreparedProjectCommit,
    ProgramSettingsChange,
    ProjectChangeSet,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectHistoryState,
    ProjectMutationOrigin,
    ProjectMutationTransaction,
    TimelineGraphChange,
    TimelineGraphParticipantState,
    TimelineTrackOrderChange,
)
from movix.editing._project_history_engine import (
    prepare_project_execute,
    prepare_project_redo,
    prepare_project_undo,
)
from movix.editing._snapshots import (
    AVClipLinkSnapshot,
    ClipSnapshot,
    PlacedClipSnapshot,
    TrackSnapshot,
    thaw_json,
)


def settings(
    rate: FrameRate = FrameRate(25, 1),
    *,
    width: int = 1_920,
    height: int = 1_080,
) -> ProgramSettings:
    return ProgramSettings(
        edit_rate=rate,
        canvas=ProgramCanvas(width, height, Fraction(1, 1)),
    )


def make_candidate(
    *,
    text_start: Time = Time.zero(),
    text_duration: Time = Time.seconds(1),
) -> _TargetProject:
    rate = FrameRate(25, 1)
    project = _TargetProject.create(
        name="Candidate",
        sequence_name="Program",
        timeline_name="Program Graph",
        program_settings=settings(),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
        metadata={"movix.project": {"labels": ["candidate"]}},
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera.mp4",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(30),
                frame_rate=rate,
                metadata={"movix.stream": {"kind": "video"}},
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(30),
                sample_rate=48_000,
                metadata={"movix.stream": {"kind": "audio"}},
            ),
        ),
        metadata={"movix.asset": {"labels": ["camera"]}},
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.VIDEO,
        metadata={"movix.track": {"kind": "video"}},
    )
    audio_track = editor.add_track(
        track_id="track-a1",
        name="A1",
        kind=TrackKind.AUDIO,
        metadata={"movix.track": {"kind": "audio"}},
    )
    subtitle_track = editor.add_track(
        track_id="track-s1",
        name="S1",
        kind=TrackKind.SUBTITLE,
        metadata={"movix.track": {"kind": "subtitle"}},
    )
    editor.insert_linked_av_clips(
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(5),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-video",
        audio_clip_id="clip-audio",
        link_id="link-1",
        video_conform=ConformPolicy.NEAREST_FRAME,
        video_metadata={"movix.clip": {"kind": "video"}},
        audio_metadata={"movix.clip": {"kind": "audio"}},
    )
    editor.insert_text_clip(
        track_id=subtitle_track.id,
        text="Caption",
        timeline_range=TimeRange(text_start, text_duration),
        name="Caption",
        clip_id="clip-text",
        metadata={"movix.clip": {"kind": "text"}},
    )
    return project


def make_reorder_candidate() -> _TargetProject:
    project = make_candidate()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="track-v2",
        name="V2",
        kind=TrackKind.VIDEO,
        metadata={"movix.track": {"role": "secondary"}},
    )
    editor.add_track(
        track_id="track-a2",
        name="A2",
        kind=TrackKind.AUDIO,
    )
    editor.add_track(
        track_id="track-s2",
        name="S2",
        kind=TrackKind.SUBTITLE,
    )
    return project


def make_history(
    *,
    entries=(),
    cursor: int = 0,
    session_id: str = "session-1",
    project_id: str = "project-1",
    sequence_id: str = "sequence-1",
) -> ProjectHistoryState:
    return ProjectHistoryState(
        session_id=session_id,
        project_id=project_id,
        sequence_id=sequence_id,
        entries=entries,
        cursor=cursor,
    )


def placed(candidate: _TargetProject, clip_id: str) -> PlacedClipSnapshot:
    timeline = candidate.timeline
    for track in timeline.tracks:
        for item in track.items:
            if item.id == clip_id:
                return PlacedClipSnapshot(track.id, ClipSnapshot.from_item(item))
    raise AssertionError(f"missing Clip {clip_id}")


def track_snapshot(
    candidate: _TargetProject,
    track_id: str = "track-s1",
) -> TrackSnapshot:
    for index, track in enumerate(candidate.timeline.tracks):
        if track.id == track_id:
            return TrackSnapshot.from_track(track, index)
    raise AssertionError(f"missing Track {track_id}")


def track_order_change(
    candidate: _TargetProject,
    *,
    track_id: str = "track-v2",
    target_ordinal: int = 0,
) -> TimelineTrackOrderChange:
    before = tuple(
        TrackSnapshot.from_track(track, index)
        for index, track in enumerate(candidate.timeline.tracks)
    )
    target_kind = candidate.timeline.get_track(track_id).kind
    kind_tracks = [
        track
        for track in candidate.timeline.tracks
        if track.kind == target_kind
    ]
    old_ordinal = next(
        ordinal for ordinal, track in enumerate(kind_tracks) if track.id == track_id
    )
    moved = kind_tracks.pop(old_ordinal)
    kind_tracks.insert(target_ordinal, moved)
    kind_index = iter(kind_tracks)
    after_tracks = tuple(
        next(kind_index) if track.kind == target_kind else track
        for track in candidate.timeline.tracks
    )
    after = tuple(
        TrackSnapshot.from_track(track, index)
        for index, track in enumerate(after_tracks)
    )
    return TimelineTrackOrderChange(
        timeline_id=candidate.timeline.id,
        before=before,
        after=after,
    )


def mutate_reorder_candidate(
    candidate: _TargetProject,
    *,
    mutation: str,
    undo: bool,
) -> None:
    editor = candidate.edit_timeline(candidate.timeline.id)
    if mutation == "order":
        editor.reorder_track("track-v1", 0 if undo else 1)
        return
    if mutation == "name":
        editor.rename_track("track-v2", "Changed elsewhere")
        return
    if mutation == "metadata":
        track = candidate.timeline.get_track("track-v2")
        editor._commit_track_updates(
            {
                track.id: Track(
                    id=track.id,
                    name=track.name,
                    kind=track.kind,
                    items=track.items,
                    metadata={"movix.track": {"role": "changed"}},
                )
            }
        )
        return
    if mutation == "membership":
        editor.insert_text_clip(
            track_id="track-s2",
            text="Out of band",
            timeline_range=TimeRange(Time.seconds(10), Time.seconds(1)),
            name="Out of band",
            clip_id="clip-out-of-band",
        )
        return
    raise AssertionError(f"unknown reorder mutation: {mutation}")


def link_snapshot(
    candidate: _TargetProject,
    link_id: str = "link-1",
) -> AVClipLinkSnapshot:
    link = candidate.timeline.get_av_clip_link(link_id)
    return AVClipLinkSnapshot.from_link(link)


def moved(placed_clip: PlacedClipSnapshot, start: Time) -> PlacedClipSnapshot:
    return replace(
        placed_clip,
        clip=replace(
            placed_clip.clip,
            timeline_range=TimeRange(start, placed_clip.clip.timeline_range.duration),
        ),
    )


def timeline_change(
    candidate: _TargetProject,
    *,
    clip_id: str = "clip-text",
    new_start: Time = Time.seconds(1),
) -> TimelineGraphChange:
    before = placed(candidate, clip_id)
    return TimelineGraphChange(
        before=TimelineGraphParticipantState(
            timeline_id=candidate.timeline.id,
            clips=(before,),
        ),
        after=TimelineGraphParticipantState(
            timeline_id=candidate.timeline.id,
            clips=(moved(before, new_start),),
        ),
    )


def linked_move_change(
    candidate: _TargetProject,
    *,
    new_start: Time,
) -> TimelineGraphChange:
    video = placed(candidate, "clip-video")
    audio = placed(candidate, "clip-audio")
    link = link_snapshot(candidate)
    return TimelineGraphChange(
        before=TimelineGraphParticipantState(
            timeline_id=candidate.timeline.id,
            clips=(video, audio),
            links=(link,),
        ),
        after=TimelineGraphParticipantState(
            timeline_id=candidate.timeline.id,
            clips=(moved(video, new_start), moved(audio, new_start)),
            links=(link,),
        ),
    )


def renamed_track_change(
    candidate: _TargetProject,
    *,
    track_id: str = "track-s1",
    new_name: str = "Captions",
) -> TimelineGraphChange:
    before_track = track_snapshot(candidate, track_id)
    participant_clip_ids = set(before_track.item_ids)
    participant_links = []
    for link in candidate.timeline.av_clip_links:
        if (
            link.video_clip_id in participant_clip_ids
            or link.audio_clip_id in participant_clip_ids
        ):
            participant_links.append(link_snapshot(candidate, link.id))
            participant_clip_ids.update(
                (link.video_clip_id, link.audio_clip_id)
            )
    clips = tuple(placed(candidate, clip_id) for clip_id in participant_clip_ids)
    after_track = replace(before_track, name=new_name)
    before = TimelineGraphParticipantState(
        timeline_id=candidate.timeline.id,
        clips=clips,
        links=tuple(participant_links),
        tracks=(before_track,),
    )
    after = TimelineGraphParticipantState(
        timeline_id=candidate.timeline.id,
        clips=clips,
        links=tuple(participant_links),
        tracks=(after_track,),
    )
    return TimelineGraphChange(before=before, after=after)


def transaction(
    changes: tuple[object, ...],
    *,
    revision: int,
    transaction_id: str = "transaction-1",
    session_id: str = "session-1",
    project_id: str = "project-1",
    sequence_id: str = "sequence-1",
    graph_id: str | None | object = object(),
) -> ProjectMutationTransaction:
    change_set = ProjectChangeSet(changes)  # type: ignore[arg-type]
    resolved_graph_id = (
        "timeline-1"
        if not isinstance(graph_id, (str, type(None)))
        and any(
            isinstance(value, (TimelineGraphChange, TimelineTrackOrderChange))
            for value in change_set.application_order
        )
        else None
        if not isinstance(graph_id, (str, type(None)))
        else graph_id
    )
    return ProjectMutationTransaction(
        session_id=session_id,
        project_id=project_id,
        sequence_id=sequence_id,
        graph_id=resolved_graph_id,
        expected_project_revision=revision,
        transaction_id=transaction_id,
        name="Project edit",
        impact_summary=("project",),
        origin=ProjectMutationOrigin.MANUAL,
        changes=change_set,
    )


def candidate_semantics(candidate: _TargetProject) -> bytes:
    return create_project_semantic_snapshot(candidate).normalized_bytes


def execute(
    candidate: _TargetProject,
    history: ProjectHistoryState,
    revision: int,
    change_values: tuple[object, ...],
    *,
    transaction_id: str = "transaction-1",
    entry_id: str = "entry-1",
    base_state_id: str = "state-1",
) -> PreparedProjectCommit | ProjectEditResult:
    return prepare_project_execute(
        candidate=candidate,
        history=history,
        project_revision=revision,
        session_id="session-1",
        base_state_id=base_state_id,
        transaction=transaction(
            change_values,
            revision=revision,
            transaction_id=transaction_id,
        ),
        entry_id=entry_id,
        prepare_id=f"prepare-{transaction_id}",
    )


def assert_rejected(
    result: object,
    code: ProjectEditingErrorCode,
) -> ProjectEditResult:
    assert isinstance(result, ProjectEditResult)
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is code
    return result


def test_execute_timeline_prepares_one_entry_revision_and_isolated_candidate() -> None:
    candidate = make_candidate()
    history = make_history()
    before_semantics = candidate_semantics(candidate)
    before_ownership = (candidate.assets, candidate.timeline)
    change = timeline_change(candidate, new_start=Time.seconds(2))

    result = execute(candidate, history, 0, (change,))

    assert isinstance(result, PreparedProjectCommit)
    assert result.next_project_revision == 1
    assert result.expected_project_revision == 0
    assert result.next_history.cursor == 1
    assert len(result.next_history.entries) == 1
    assert result.next_history.entries[0].committed_from_revision == 0
    assert result.next_history.entries[0].committed_to_revision == 1
    assert placed(result.next_candidate, "clip-text").clip.timeline_range.start == Time.seconds(2)
    assert candidate_semantics(candidate) == before_semantics
    assert candidate.assets is before_ownership[0]
    assert candidate.timeline is before_ownership[1]
    assert result.next_candidate is not candidate
    assert result.next_candidate.assets is not candidate.assets
    assert result.next_candidate.timeline is not candidate.timeline
    source_asset = candidate.get_asset("asset-1")
    result_asset = result.next_candidate.get_asset("asset-1")
    assert result_asset is not source_asset
    assert result_asset.streams is not source_asset.streams
    assert all(
        result_stream is not source_stream
        for result_stream, source_stream in zip(
            result_asset.streams,
            source_asset.streams,
            strict=True,
        )
    )
    source_timeline = candidate.timeline
    result_timeline = result.next_candidate.timeline
    assert result_timeline.tracks is not source_timeline.tracks
    assert result_timeline.av_clip_links is not source_timeline.av_clip_links
    for result_track, source_track in zip(
        result_timeline.tracks,
        source_timeline.tracks,
        strict=True,
    ):
        assert result_track is not source_track
        assert result_track.items is not source_track.items
        assert all(
            result_item is not source_item
            for result_item, source_item in zip(
                result_track.items,
                source_track.items,
                strict=True,
            )
        )
    assert not hasattr(result, "commit")
    assert not hasattr(result, "consume")
    assert ProjectEditStatus.COMMITTED not in tuple(
        value for value in fields(result) if value.name == "status"
    )


def test_execute_rename_track_uses_precise_track_participant_and_preserves_av_graph() -> None:
    candidate = make_candidate()
    history = make_history()
    before_semantics = candidate_semantics(candidate)
    change = renamed_track_change(
        candidate,
        track_id="track-v1",
        new_name="Primary V",
    )

    result = execute(candidate, history, 0, (change,))

    assert isinstance(result, PreparedProjectCommit)
    assert result.next_project_revision == 1
    assert result.next_history.cursor == 1
    renamed = result.next_candidate.timeline.get_track("track-v1")
    original = candidate.timeline.get_track("track-v1")
    assert renamed.name == "Primary V"
    assert renamed.id == original.id
    assert renamed.kind is TrackKind.VIDEO
    assert renamed.metadata == original.metadata
    assert renamed.items == original.items
    assert next(
        index
        for index, track in enumerate(result.next_candidate.timeline.tracks)
        if track.id == renamed.id
    ) == next(
        index
        for index, track in enumerate(candidate.timeline.tracks)
        if track.id == original.id
    )
    assert result.next_candidate.timeline.get_av_clip_link("link-1") == (
        candidate.timeline.get_av_clip_link("link-1")
    )
    entry_change = result.next_history.entries[0].change_set.application_order[0]
    assert isinstance(entry_change, TimelineGraphChange)
    assert entry_change.before.tracks == change.before.tracks
    assert entry_change.after.tracks == change.after.tracks
    assert candidate_semantics(candidate) == before_semantics


def test_rename_track_history_replays_undo_redo_and_rejects_conflict_and_stale() -> None:
    candidate = make_candidate()
    history = make_history()
    change = renamed_track_change(candidate)
    prepared = execute(candidate, history, 0, (change,))
    assert isinstance(prepared, PreparedProjectCommit)

    undone = prepare_project_undo(
        candidate=prepared.next_candidate,
        history=prepared.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-undo",
        prepare_id="prepare-undo",
    )
    assert isinstance(undone, PreparedProjectCommit)
    assert undone.next_candidate.timeline.get_track("track-s1").name == "S1"

    redone = prepare_project_redo(
        candidate=undone.next_candidate,
        history=undone.next_history,
        project_revision=2,
        session_id="session-1",
        base_state_id="state-redo",
        prepare_id="prepare-redo",
    )
    assert isinstance(redone, PreparedProjectCommit)
    assert redone.next_candidate.timeline.get_track("track-s1").name == "Captions"

    conflict_candidate = make_candidate()
    conflict_candidate.edit_timeline(
        conflict_candidate.timeline.id
    ).rename_track("track-s1", "Changed elsewhere")
    conflict_history = make_history()
    conflict = execute(
        conflict_candidate,
        conflict_history,
        0,
        (change,),
        transaction_id="transaction-track-conflict",
    )
    assert_rejected(conflict, ProjectEditingErrorCode.MUTATION_CONFLICT)
    assert (
        conflict_candidate.timeline.get_track("track-s1").name
        == "Changed elsewhere"
    )
    assert conflict_history == make_history()

    stale_candidate = make_candidate()
    stale_history = make_history()
    stale = prepare_project_execute(
        candidate=stale_candidate,
        history=stale_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-stale",
        transaction=transaction(
            (renamed_track_change(stale_candidate),),
            revision=0,
            transaction_id="transaction-track-stale",
        ),
        entry_id="entry-track-stale",
        prepare_id="prepare-track-stale",
    )
    assert_rejected(stale, ProjectEditingErrorCode.PROJECT_STALE)
    assert stale_candidate.timeline.get_track("track-s1").name == "S1"
    assert stale_history == make_history()


def test_track_reorder_uses_only_full_track_order_and_replays_atomically() -> None:
    candidate = make_reorder_candidate()
    history = make_history()
    before_semantics = candidate_semantics(candidate)
    change = track_order_change(candidate)

    result = execute(candidate, history, 0, (change,))

    assert isinstance(result, PreparedProjectCommit)
    assert result.next_project_revision == 1
    assert result.next_history.cursor == 1
    assert result.next_candidate.timeline.tracks == tuple(
        result.next_candidate.timeline.get_track(track_id)
        for track_id in (
            "track-v2",
            "track-a1",
            "track-s1",
            "track-v1",
            "track-a2",
            "track-s2",
        )
    )
    assert result.next_candidate.timeline.get_item("clip-video").id == "clip-video"
    assert result.next_candidate.timeline.get_item("clip-audio").id == "clip-audio"
    assert result.next_candidate.timeline.get_item("clip-text").id == "clip-text"
    assert result.next_candidate.timeline.get_av_clip_link("link-1") == (
        candidate.timeline.get_av_clip_link("link-1")
    )
    entry_change = result.next_history.entries[0].change_set.application_order[0]
    assert isinstance(entry_change, TimelineTrackOrderChange)
    assert len(entry_change.before) == len(candidate.timeline.tracks)
    assert len(entry_change.after) == len(candidate.timeline.tracks)
    assert not hasattr(entry_change, "clips")
    assert not hasattr(entry_change, "links")
    before_by_id = {track.track_id: track for track in entry_change.before}
    after_by_id = {track.track_id: track for track in entry_change.after}
    assert set(before_by_id) == set(after_by_id)
    for track_id, before_track in before_by_id.items():
        after_track = after_by_id[track_id]
        assert (
            before_track.kind,
            before_track.name,
            before_track.metadata,
            before_track.item_ids,
        ) == (
            after_track.kind,
            after_track.name,
            after_track.metadata,
            after_track.item_ids,
        )
    assert candidate_semantics(candidate) == before_semantics

    undone = prepare_project_undo(
        candidate=result.next_candidate,
        history=result.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-undo-reorder",
        prepare_id="prepare-undo-reorder",
    )
    assert isinstance(undone, PreparedProjectCommit)
    assert tuple(track.id for track in undone.next_candidate.timeline.tracks) == (
        "track-v1",
        "track-a1",
        "track-s1",
        "track-v2",
        "track-a2",
        "track-s2",
    )
    assert undone.next_project_revision == 2

    redone = prepare_project_redo(
        candidate=undone.next_candidate,
        history=undone.next_history,
        project_revision=2,
        session_id="session-1",
        base_state_id="state-redo-reorder",
        prepare_id="prepare-redo-reorder",
    )
    assert isinstance(redone, PreparedProjectCommit)
    assert tuple(track.id for track in redone.next_candidate.timeline.tracks) == (
        "track-v2",
        "track-a1",
        "track-s1",
        "track-v1",
        "track-a2",
        "track-s2",
    )
    assert redone.next_project_revision == 3


def test_track_reorder_conflict_and_stale_preserve_inputs() -> None:
    candidate = make_reorder_candidate()
    history = make_history()
    change = track_order_change(candidate)

    conflict_candidate = make_reorder_candidate()
    conflict_candidate.edit_timeline(
        conflict_candidate.timeline.id
    ).reorder_track("track-v1", 1)
    conflict = execute(
        conflict_candidate,
        history,
        0,
        (change,),
        transaction_id="transaction-reorder-conflict",
    )
    assert_rejected(conflict, ProjectEditingErrorCode.MUTATION_CONFLICT)
    assert tuple(
        track.id for track in conflict_candidate.timeline.tracks
    ) == (
        "track-v2",
        "track-a1",
        "track-s1",
        "track-v1",
        "track-a2",
        "track-s2",
    )
    assert history == make_history()

    stale = prepare_project_execute(
        candidate=candidate,
        history=history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-reorder-stale",
        transaction=transaction(
            (change,),
            revision=0,
            transaction_id="transaction-reorder-stale",
        ),
        entry_id="entry-reorder-stale",
        prepare_id="prepare-reorder-stale",
    )
    assert_rejected(stale, ProjectEditingErrorCode.PROJECT_STALE)
    assert candidate_semantics(candidate) == candidate_semantics(
        make_reorder_candidate()
    )
    assert history == make_history()


@pytest.mark.parametrize(
    "mutation", ("order", "name", "metadata", "membership")
)
def test_track_reorder_undo_conflict_preserves_candidate_history_and_revision(
    mutation: str,
) -> None:
    candidate = make_reorder_candidate()
    prepared = execute(
        candidate,
        make_history(),
        0,
        (track_order_change(candidate),),
    )
    assert isinstance(prepared, PreparedProjectCommit)

    conflict_candidate = prepared.next_candidate
    mutate_reorder_candidate(conflict_candidate, mutation=mutation, undo=True)
    before_candidate = candidate_semantics(conflict_candidate)
    before_timeline = conflict_candidate.timeline
    history = prepared.next_history
    before_history = history
    project_revision = 1

    result = prepare_project_undo(
        candidate=conflict_candidate,
        history=history,
        project_revision=project_revision,
        session_id="session-1",
        base_state_id="state-undo-reorder-conflict",
        prepare_id=f"prepare-undo-reorder-{mutation}",
    )

    assert_rejected(result, ProjectEditingErrorCode.HISTORY_CONFLICT)
    assert candidate_semantics(conflict_candidate) == before_candidate
    assert conflict_candidate.timeline is before_timeline
    assert history is before_history
    assert history.entries == prepared.next_history.entries
    assert history.cursor == prepared.next_history.cursor == 1
    assert project_revision == 1


@pytest.mark.parametrize(
    "mutation", ("order", "name", "metadata", "membership")
)
def test_track_reorder_redo_conflict_preserves_candidate_history_and_revision(
    mutation: str,
) -> None:
    candidate = make_reorder_candidate()
    prepared = execute(
        candidate,
        make_history(),
        0,
        (track_order_change(candidate),),
    )
    assert isinstance(prepared, PreparedProjectCommit)
    undone = prepare_project_undo(
        candidate=prepared.next_candidate,
        history=prepared.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-undo-reorder-before-conflict",
        prepare_id="prepare-undo-reorder-before-conflict",
    )
    assert isinstance(undone, PreparedProjectCommit)

    conflict_candidate = undone.next_candidate
    mutate_reorder_candidate(conflict_candidate, mutation=mutation, undo=False)
    before_candidate = candidate_semantics(conflict_candidate)
    before_timeline = conflict_candidate.timeline
    history = undone.next_history
    before_history = history
    project_revision = 2

    result = prepare_project_redo(
        candidate=conflict_candidate,
        history=history,
        project_revision=project_revision,
        session_id="session-1",
        base_state_id="state-redo-reorder-conflict",
        prepare_id=f"prepare-redo-reorder-{mutation}",
    )

    assert_rejected(result, ProjectEditingErrorCode.HISTORY_CONFLICT)
    assert candidate_semantics(conflict_candidate) == before_candidate
    assert conflict_candidate.timeline is before_timeline
    assert history is before_history
    assert history.entries == undone.next_history.entries
    assert history.cursor == undone.next_history.cursor == 0
    assert history.can_redo
    assert project_revision == 2


def test_execute_canvas_consumes_m3_and_empty_or_duplicate_settings_are_no_op() -> None:
    candidate = make_candidate()
    history = make_history()
    replacement = settings(width=1_080, height=1_920)

    prepared = execute(
        candidate,
        history,
        0,
        (ProgramSettingsChange("sequence-1", candidate.sequence.program_settings, replacement),),
    )

    assert isinstance(prepared, PreparedProjectCommit)
    assert prepared.graph_id is None
    assert prepared.next_candidate.sequence.program_settings == replacement
    assert not hasattr(prepared.next_candidate.timeline, "edit_rate")
    assert candidate.sequence.program_settings == settings()

    for changes in (
        (),
        (
            ProgramSettingsChange(
                "sequence-1",
                candidate.sequence.program_settings,
                candidate.sequence.program_settings,
            ),
        ),
    ):
        result = execute(candidate, history, 0, changes, transaction_id=f"noop-{len(changes)}")
        assert isinstance(result, ProjectEditResult)
        assert result.status is ProjectEditStatus.NO_OP
        assert history.cursor == 0
        assert history.entries == ()


def test_composite_uses_application_order_and_undo_redo_use_strict_inverse_order() -> None:
    candidate = make_candidate(text_start=Time(1, 25))
    history = make_history()
    graph_change = timeline_change(candidate, new_start=Time.zero())
    rate_change = ProgramSettingsChange(
        "sequence-1",
        candidate.sequence.program_settings,
        settings(FrameRate(30, 1)),
    )
    change_set = ProjectChangeSet((graph_change, rate_change))
    assert change_set.canonical_changes == (rate_change, graph_change)
    assert change_set.application_order == (graph_change, rate_change)

    prepared = execute(candidate, history, 0, (graph_change, rate_change))

    assert isinstance(prepared, PreparedProjectCommit)
    assert len(prepared.next_history.entries) == 1
    assert prepared.next_candidate.sequence.program_settings.edit_rate == FrameRate(30, 1)
    assert placed(prepared.next_candidate, "clip-text").clip.timeline_range.start == Time.zero()

    undone = prepare_project_undo(
        candidate=prepared.next_candidate,
        history=prepared.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-2",
        prepare_id="prepare-undo",
    )
    assert isinstance(undone, PreparedProjectCommit)
    assert undone.next_history.entries == prepared.next_history.entries
    assert undone.next_history.cursor == 0
    assert undone.next_project_revision == 2
    assert undone.next_candidate.sequence.program_settings.edit_rate == FrameRate(25, 1)
    assert placed(undone.next_candidate, "clip-text").clip.timeline_range.start == Time(1, 25)

    redone = prepare_project_redo(
        candidate=undone.next_candidate,
        history=undone.next_history,
        project_revision=2,
        session_id="session-1",
        base_state_id="state-3",
        prepare_id="prepare-redo",
    )
    assert isinstance(redone, PreparedProjectCommit)
    assert redone.next_history.entries == prepared.next_history.entries
    assert redone.next_history.cursor == 1
    assert redone.next_project_revision == 3
    assert redone.next_candidate.sequence.program_settings.edit_rate == FrameRate(30, 1)
    assert placed(redone.next_candidate, "clip-text").clip.timeline_range.start == Time.zero()


def test_interleaved_timeline_canvas_timeline_rate_history_is_one_linear_sequence() -> None:
    candidate = make_candidate()
    history = make_history()
    revision = 0
    values = (
        (timeline_change(candidate, new_start=Time.seconds(1)), "entry-t1"),
        (
            ProgramSettingsChange(
                "sequence-1",
                settings(),
                settings(width=1_280),
            ),
            "entry-canvas",
        ),
    )
    for index, (change, entry_id) in enumerate(values, start=1):
        result = execute(
            candidate,
            history,
            revision,
            (change,),
            transaction_id=f"transaction-{index}",
            entry_id=entry_id,
            base_state_id=f"state-{index}",
        )
        assert isinstance(result, PreparedProjectCommit)
        candidate, history, revision = (
            result.next_candidate,
            result.next_history,
            result.next_project_revision,
        )

    second_timeline = timeline_change(candidate, new_start=Time.seconds(2))
    third = execute(
        candidate,
        history,
        revision,
        (second_timeline,),
        transaction_id="transaction-3",
        entry_id="entry-t2",
    )
    assert isinstance(third, PreparedProjectCommit)
    candidate, history, revision = third.next_candidate, third.next_history, 3
    rate = ProgramSettingsChange(
        "sequence-1",
        candidate.sequence.program_settings,
        settings(FrameRate(50, 1), width=1_280),
    )
    fourth = execute(
        candidate,
        history,
        revision,
        (rate,),
        transaction_id="transaction-4",
        entry_id="entry-rate",
    )
    assert isinstance(fourth, PreparedProjectCommit)
    assert tuple(value.entry_id for value in fourth.next_history.entries) == (
        "entry-t1",
        "entry-canvas",
        "entry-t2",
        "entry-rate",
    )


def test_undo_branch_is_truncated_only_by_successful_non_no_op_execute() -> None:
    candidate = make_candidate()
    history = make_history()
    first = execute(
        candidate,
        history,
        0,
        (timeline_change(candidate, new_start=Time.seconds(1)),),
    )
    assert isinstance(first, PreparedProjectCommit)
    second_change = timeline_change(first.next_candidate, new_start=Time.seconds(2))
    second = execute(
        first.next_candidate,
        first.next_history,
        1,
        (second_change,),
        transaction_id="transaction-2",
        entry_id="entry-2",
        base_state_id="state-2",
    )
    assert isinstance(second, PreparedProjectCommit)
    undone = prepare_project_undo(
        candidate=second.next_candidate,
        history=second.next_history,
        project_revision=2,
        session_id="session-1",
        base_state_id="state-3",
        prepare_id="prepare-undo",
    )
    assert isinstance(undone, PreparedProjectCommit)
    assert undone.next_history.cursor == 1
    assert len(undone.next_history.entries) == 2
    undone_twice = prepare_project_undo(
        candidate=undone.next_candidate,
        history=undone.next_history,
        project_revision=3,
        session_id="session-1",
        base_state_id="state-4",
        prepare_id="prepare-undo-twice",
    )
    assert isinstance(undone_twice, PreparedProjectCommit)
    assert undone_twice.next_history.cursor == 0
    assert len(undone_twice.next_history.entries) == 2

    no_op = execute(
        undone_twice.next_candidate,
        undone_twice.next_history,
        4,
        (),
        transaction_id="transaction-noop",
    )
    assert isinstance(no_op, ProjectEditResult)
    assert no_op.status is ProjectEditStatus.NO_OP
    assert undone_twice.next_history.can_redo

    conflict_change = timeline_change(first.next_candidate, new_start=Time.seconds(3))
    conflict = execute(
        undone_twice.next_candidate,
        undone_twice.next_history,
        4,
        (conflict_change,),
        transaction_id="transaction-conflict",
    )
    assert_rejected(conflict, ProjectEditingErrorCode.MUTATION_CONFLICT)
    assert undone_twice.next_history.can_redo

    stale_transaction = transaction(
        (timeline_change(undone_twice.next_candidate, new_start=Time.seconds(3)),),
        revision=3,
        transaction_id="transaction-stale",
    )
    stale = prepare_project_execute(
        candidate=undone_twice.next_candidate,
        history=undone_twice.next_history,
        project_revision=4,
        session_id="session-1",
        base_state_id="state-5",
        transaction=stale_transaction,
        entry_id="entry-stale",
        prepare_id="prepare-stale",
    )
    assert_rejected(stale, ProjectEditingErrorCode.PROJECT_STALE)
    assert undone_twice.next_history.can_redo

    branched = execute(
        undone_twice.next_candidate,
        undone_twice.next_history,
        4,
        (timeline_change(undone_twice.next_candidate, new_start=Time.seconds(4)),),
        transaction_id="transaction-branch",
        entry_id="entry-branch",
    )
    assert isinstance(branched, PreparedProjectCommit)
    assert tuple(value.entry_id for value in branched.next_history.entries) == (
        "entry-branch",
    )


def test_linked_av_change_succeeds_and_incomplete_companion_or_wrong_state_is_atomic() -> None:
    candidate = make_candidate()
    history = make_history()
    before = candidate_semantics(candidate)
    linked = linked_move_change(candidate, new_start=Time.seconds(8))

    prepared = execute(candidate, history, 0, (linked,))
    assert isinstance(prepared, PreparedProjectCommit)
    timeline = prepared.next_candidate.timeline
    assert timeline.get_item("clip-video").timeline_range.start == Time.seconds(8)
    assert timeline.get_item("clip-audio").timeline_range.start == Time.seconds(8)
    assert timeline.get_av_clip_link("link-1").video_clip_id == "clip-video"

    video = placed(candidate, "clip-video")
    incomplete = TimelineGraphChange(
        before=TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=(video,),
        ),
        after=TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=(moved(video, Time.seconds(9)),),
        ),
    )
    rejected = execute(
        candidate,
        history,
        0,
        (incomplete,),
        transaction_id="transaction-incomplete",
    )
    rejected_result = assert_rejected(
        rejected,
        ProjectEditingErrorCode.INVALID_TRANSACTION,
    )
    assert rejected_result.error is not None
    details = thaw_json(rejected_result.error.details)
    assert details["reason"] == "linked_companion_missing"

    wrong_before = TimelineGraphChange(
        before=linked.after,
        after=linked.before,
    )
    conflict = execute(
        candidate,
        history,
        0,
        (wrong_before,),
        transaction_id="transaction-conflict",
    )
    assert_rejected(conflict, ProjectEditingErrorCode.MUTATION_CONFLICT)
    assert candidate_semantics(candidate) == before
    assert history == make_history()


def test_wrong_track_and_core_failure_preserve_structured_cause_and_inputs() -> None:
    candidate = make_candidate()
    history = make_history()
    change = timeline_change(candidate, new_start=Time.seconds(1))
    wrong_target = replace(change.after.clips[0], track_id="track-v1")
    invalid = TimelineGraphChange(
        before=change.before,
        after=TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=(wrong_target,),
        ),
    )
    candidate_before = candidate_semantics(candidate)

    result = execute(candidate, history, 0, (invalid,))

    rejected = assert_rejected(result, ProjectEditingErrorCode.TRANSACTION_FAILED)
    details = thaw_json(rejected.error.details)  # type: ignore[union-attr]
    assert details["core_code"] == ErrorCode.TRACK_TYPE_MISMATCH.value
    assert details["reason"] == ErrorCode.TRACK_TYPE_MISMATCH.value
    assert "path" in details
    assert candidate_semantics(candidate) == candidate_before
    assert history == make_history()


@pytest.mark.parametrize(
    ("kind", "expected_code"),
    (
        ("session", ProjectEditingErrorCode.SESSION_STALE),
        ("project", ProjectEditingErrorCode.PROJECT_STALE),
        ("sequence", ProjectEditingErrorCode.TARGET_STALE),
        ("graph", ProjectEditingErrorCode.TARGET_STALE),
        ("revision", ProjectEditingErrorCode.PROJECT_STALE),
    ),
)
def test_execute_rejects_each_exact_correlation_mismatch(
    kind: str,
    expected_code: ProjectEditingErrorCode,
) -> None:
    candidate = make_candidate()
    history = make_history()
    change = timeline_change(candidate)
    kwargs = {
        "revision": 0,
        "session_id": "session-1",
        "project_id": "project-1",
        "sequence_id": "sequence-1",
        "graph_id": "timeline-1",
    }
    call_session_id = "session-1"
    project_revision = 0
    if kind == "session":
        call_session_id = "other-session"
    elif kind == "project":
        kwargs["project_id"] = "other-project"
    elif kind == "sequence":
        kwargs["sequence_id"] = "other-sequence"
    elif kind == "graph":
        kwargs["graph_id"] = "other-graph"
        change = replace(
            change,
            before=replace(change.before, timeline_id="other-graph"),
            after=replace(change.after, timeline_id="other-graph"),
        )
    elif kind == "revision":
        project_revision = 1
    tx = transaction((change,), **kwargs)  # type: ignore[arg-type]

    result = prepare_project_execute(
        candidate=candidate,
        history=history,
        project_revision=project_revision,
        session_id=call_session_id,
        base_state_id="state-1",
        transaction=tx,
        entry_id="entry-1",
        prepare_id="prepare-1",
    )

    assert_rejected(result, expected_code)
    assert history == make_history()
    assert candidate.timeline.get_item(
        "clip-text"
    ).timeline_range.start == Time.zero()


def test_invalid_base_state_shape_is_rejected_without_candidate_construction() -> None:
    candidate = make_candidate()
    result = prepare_project_execute(
        candidate=candidate,
        history=make_history(),
        project_revision=0,
        session_id="session-1",
        base_state_id=" ",
        transaction=transaction((timeline_change(candidate),), revision=0),
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    assert_rejected(result, ProjectEditingErrorCode.INVALID_TRANSACTION)


@pytest.mark.parametrize(
    ("history", "code"),
    (
        (make_history(session_id="other-session"), ProjectEditingErrorCode.SESSION_STALE),
        (make_history(project_id="other-project"), ProjectEditingErrorCode.PROJECT_STALE),
        (make_history(sequence_id="other-sequence"), ProjectEditingErrorCode.TARGET_STALE),
    ),
)
def test_history_state_correlation_mismatch_is_typed_before_candidate_build(
    history: ProjectHistoryState,
    code: ProjectEditingErrorCode,
) -> None:
    candidate = make_candidate()
    result = prepare_project_execute(
        candidate=candidate,
        history=history,
        project_revision=0,
        session_id="session-1",
        base_state_id="state-1",
        transaction=transaction((timeline_change(candidate),), revision=0),
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    assert_rejected(result, code)


def test_history_conflict_detects_wrong_after_for_undo_and_wrong_before_for_redo() -> None:
    candidate = make_candidate()
    prepared = execute(
        candidate,
        make_history(),
        0,
        (timeline_change(candidate, new_start=Time.seconds(1)),),
    )
    assert isinstance(prepared, PreparedProjectCommit)
    tampered = engine.clone_target_project(prepared.next_candidate)
    tampered.edit_timeline("timeline-1").move(
        "clip-text",
        new_start=Time.seconds(2),
    )
    undo_conflict = prepare_project_undo(
        candidate=tampered,
        history=prepared.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-2",
        prepare_id="prepare-undo",
    )
    assert_rejected(undo_conflict, ProjectEditingErrorCode.HISTORY_CONFLICT)

    undone = prepare_project_undo(
        candidate=prepared.next_candidate,
        history=prepared.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-3",
        prepare_id="prepare-undo-ok",
    )
    assert isinstance(undone, PreparedProjectCommit)
    tampered_before = engine.clone_target_project(undone.next_candidate)
    tampered_before.edit_timeline("timeline-1").move(
        "clip-text",
        new_start=Time.seconds(3),
    )
    redo_conflict = prepare_project_redo(
        candidate=tampered_before,
        history=undone.next_history,
        project_revision=2,
        session_id="session-1",
        base_state_id="state-4",
        prepare_id="prepare-redo",
    )
    assert_rejected(redo_conflict, ProjectEditingErrorCode.HISTORY_CONFLICT)


def test_nothing_to_undo_and_nothing_to_redo_are_typed_and_side_effect_free() -> None:
    candidate = make_candidate()
    history = make_history()
    before = candidate_semantics(candidate)
    undo = prepare_project_undo(
        candidate=candidate,
        history=history,
        project_revision=0,
        session_id="session-1",
        base_state_id="state-1",
        prepare_id="prepare-undo",
    )
    assert_rejected(undo, ProjectEditingErrorCode.NOTHING_TO_UNDO)

    prepared = execute(candidate, history, 0, (timeline_change(candidate),))
    assert isinstance(prepared, PreparedProjectCommit)
    redo = prepare_project_redo(
        candidate=prepared.next_candidate,
        history=prepared.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-2",
        prepare_id="prepare-redo",
    )
    assert_rejected(redo, ProjectEditingErrorCode.NOTHING_TO_REDO)
    assert candidate_semantics(candidate) == before
    assert history == make_history()


@pytest.mark.parametrize("operation", ("execute", "undo", "redo"))
def test_final_core_failure_for_each_operation_returns_structured_error_and_no_inputs_change(
    operation: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = make_candidate()
    first = execute(base, make_history(), 0, (timeline_change(base),))
    assert isinstance(first, PreparedProjectCommit)
    if operation == "execute":
        candidate, history, revision = base, make_history(), 0
    elif operation == "undo":
        candidate, history, revision = first.next_candidate, first.next_history, 1
    else:
        undone = prepare_project_undo(
            candidate=first.next_candidate,
            history=first.next_history,
            project_revision=1,
            session_id="session-1",
            base_state_id="state-u",
            prepare_id="prepare-u",
        )
        assert isinstance(undone, PreparedProjectCommit)
        candidate, history, revision = undone.next_candidate, undone.next_history, 2
    before_candidate = candidate_semantics(candidate)
    before_candidate_ownership = (
        candidate.assets,
        candidate.timeline,
        candidate.timeline.tracks,
        candidate.timeline.av_clip_links,
    )
    before_history = history
    original_validate = _TargetProject.validate
    calls = 0

    def fail_final(project: _TargetProject) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            original_validate(project)
            return
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Injected validation failure",
            entity_id="project-1",
            path="project",
            details={"reason": "injected_model_failure", "phase": operation},
        )

    monkeypatch.setattr(_TargetProject, "validate", fail_final)
    if operation == "execute":
        result = execute(candidate, history, revision, (timeline_change(candidate),))
    elif operation == "undo":
        result = prepare_project_undo(
            candidate=candidate,
            history=history,
            project_revision=revision,
            session_id="session-1",
            base_state_id="state-f",
            prepare_id="prepare-f",
        )
    else:
        result = prepare_project_redo(
            candidate=candidate,
            history=history,
            project_revision=revision,
            session_id="session-1",
            base_state_id="state-f",
            prepare_id="prepare-f",
        )
    rejected = assert_rejected(result, ProjectEditingErrorCode.TRANSACTION_FAILED)
    details = thaw_json(rejected.error.details)  # type: ignore[union-attr]
    assert details["core_code"] == ErrorCode.INVALID_PROJECT.value
    assert details["reason"] == "injected_model_failure"
    assert details["entity_id"] == "project-1"
    assert details["path"] == "project"
    monkeypatch.setattr(_TargetProject, "validate", original_validate)
    assert candidate_semantics(candidate) == before_candidate
    assert candidate.assets is before_candidate_ownership[0]
    assert candidate.timeline is before_candidate_ownership[1]
    assert candidate.timeline.tracks is (
        before_candidate_ownership[2]
    )
    assert candidate.timeline.av_clip_links is (
        before_candidate_ownership[3]
    )
    assert history is before_history


def test_engine_does_not_use_project_json_and_private_names_stay_private(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidate = make_candidate()

    def forbidden_json(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("Project JSON entry points must not be used")

    for name in ("save_json", "load_json"):
        monkeypatch.setattr(_TargetProject, name, forbidden_json)
    result = execute(candidate, make_history(), 0, (timeline_change(candidate),))
    assert isinstance(result, PreparedProjectCommit)
    assert len(editing.__all__) == 48
    assert len(editing.__all__) == len(set(editing.__all__))
    for name in (
        "ProjectPreparationResult",
        "prepare_project_execute",
        "prepare_project_undo",
        "prepare_project_redo",
    ):
        assert name not in editing.__all__
        assert not hasattr(editing, name)


def test_transaction_entry_and_prepared_shapes_contain_no_action_or_platform_fields() -> None:
    candidate = make_candidate()
    tx = transaction((timeline_change(candidate),), revision=0)
    result = prepare_project_execute(
        candidate=candidate,
        history=make_history(),
        project_revision=0,
        session_id="session-1",
        base_state_id="state-1",
        transaction=tx,
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    assert isinstance(result, PreparedProjectCommit)
    forbidden_fragments = (
        "callback",
        "closure",
        "observer",
        "consume",
        "widget",
        "qt",
        "pyav",
        "file",
        "thread",
        "future",
    )
    for value in (tx, result.next_history.entries[0], result):
        names = {field.name.lower() for field in fields(value)}
        assert all(
            fragment not in name
            for name in names
            for fragment in forbidden_fragments
        )
        assert all(not callable(getattr(value, field.name)) for field in fields(value))
