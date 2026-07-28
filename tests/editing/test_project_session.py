from __future__ import annotations

import ast
import copy
import io
from collections.abc import Mapping
from concurrent.futures import Future
from dataclasses import fields, is_dataclass, replace
from fractions import Fraction
from pathlib import Path
from threading import Thread

import pytest

import movix.app as app
import movix.core as core
import movix.editing as editing
import movix.editing._project_session as session_module
from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._legacy_v02_materialization import (
    LegacyV02SequenceProgramCandidate,
    materialize_legacy_v02_sequence_program_candidate,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.editing._project_history import (
    PreparedProjectCommit,
    ProgramSettingsChange,
    ProjectChangeSet,
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectMutationOrigin,
    ProjectMutationTransaction,
    TimelineGraphChange,
    TimelineGraphParticipantState,
)
from movix.editing._project_semantics import (
    ProjectSemanticSnapshot,
    project_semantic_snapshot,
)
from movix.editing._project_session import (
    ProjectSaveSimulationStatus,
    ProjectSession,
)
from movix.editing._snapshots import ClipSnapshot, PlacedClipSnapshot


def make_candidate(
    *,
    project_label: str = "candidate",
    sequence_name: str = "Program",
    asset_uri: str = "media/camera.mp4",
    stream_label: str = "camera-video",
    binding_index: int = 2,
    rotation: int = 90,
    text_start: Time = Time.zero(),
    canvas_width: int = 1_920,
    conform: ConformPolicy = ConformPolicy.NEAREST_FRAME,
) -> LegacyV02SequenceProgramCandidate:
    rate = FrameRate(25, 1)
    project = Project.create(
        name="Candidate",
        project_id="project-1",
        metadata={"movix.project": {"labels": [project_label]}},
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        uri=asset_uri,
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(30),
                frame_rate=rate,
                presentation_offset=Time.frames(1, rate),
                display_transform=VideoDisplayTransform(rotation, True),
                binding=ContainerStreamBinding(
                    binding_index,
                    StreamKind.VIDEO,
                    format_stream_id=7,
                ),
                metadata={"movix.stream": {"label": stream_label}},
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(30),
                sample_rate=48_000,
                presentation_offset=Time(1, 48_000),
                binding=ContainerStreamBinding(
                    binding_index + 1,
                    StreamKind.AUDIO,
                    format_stream_id=8,
                ),
                metadata={"movix.stream": {"label": "camera-audio"}},
            ),
        ),
        metadata={"movix.asset": {"labels": ["camera"]}},
    )
    timeline = project.create_timeline(
        timeline_id="timeline-1",
        name="Program Graph",
        edit_rate=rate,
        metadata={"movix.timeline": {"labels": ["program"]}},
    )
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
        asset_source_range=TimeRange(Time.frames(3, rate), Time.seconds(2)),
        video_clip_id="clip-video",
        audio_clip_id="clip-audio",
        link_id="link-1",
        video_conform=conform,
        video_metadata={"movix.clip": {"kind": "video"}},
        audio_metadata={"movix.clip": {"kind": "audio"}},
    )
    editor.insert_text_clip(
        track_id=subtitle_track.id,
        text="Caption",
        timeline_range=TimeRange(text_start, Time.seconds(1)),
        name="Caption",
        clip_id="clip-text",
        metadata={"movix.clip": {"kind": "text"}},
    )
    project.set_main_timeline(timeline.id)
    return materialize_legacy_v02_sequence_program_candidate(
        legacy_project=project,
        sequence_id="sequence-1",
        sequence_name=sequence_name,
        timeline_id="timeline-1",
        program_settings=ProgramSettings(
            edit_rate=rate,
            canvas=ProgramCanvas(canvas_width, 1_080, Fraction(1, 1)),
        ),
    )


def placed(
    candidate: LegacyV02SequenceProgramCandidate,
    clip_id: str = "clip-text",
) -> PlacedClipSnapshot:
    timeline = candidate.project.get_timeline(candidate.timeline_id)
    for track in timeline.tracks:
        for item in track.items:
            if item.id == clip_id:
                return PlacedClipSnapshot(track.id, ClipSnapshot.from_item(item))
    raise AssertionError(f"missing Clip {clip_id}")


def move_transaction(
    observation,
    *,
    start: Time,
    transaction_id: str = "transaction-move",
    expected_revision: int | None = None,
) -> ProjectMutationTransaction:
    before = placed(observation.candidate)
    after = replace(
        before,
        clip=replace(
            before.clip,
            timeline_range=TimeRange(start, before.clip.timeline_range.duration),
        ),
    )
    change = TimelineGraphChange(
        before=TimelineGraphParticipantState(
            timeline_id=observation.graph_id,
            clips=(before,),
        ),
        after=TimelineGraphParticipantState(
            timeline_id=observation.graph_id,
            clips=(after,),
        ),
    )
    return ProjectMutationTransaction(
        session_id=observation.session_id,
        project_id=observation.project_id,
        sequence_id=observation.sequence_id,
        graph_id=observation.graph_id,
        expected_project_revision=(
            observation.project_revision
            if expected_revision is None
            else expected_revision
        ),
        transaction_id=transaction_id,
        name="Move caption",
        impact_summary=("timeline",),
        origin=ProjectMutationOrigin.MANUAL,
        changes=ProjectChangeSet((change,)),
    )


def settings_transaction(
    observation,
    *,
    width: int,
    transaction_id: str = "transaction-settings",
) -> ProjectMutationTransaction:
    before = observation.candidate.program_settings
    after = ProgramSettings(
        edit_rate=before.edit_rate,
        canvas=ProgramCanvas(width, before.canvas.height_pixels, Fraction(1, 1)),
    )
    return ProjectMutationTransaction(
        session_id=observation.session_id,
        project_id=observation.project_id,
        sequence_id=observation.sequence_id,
        graph_id=None,
        expected_project_revision=observation.project_revision,
        transaction_id=transaction_id,
        name="Change Canvas",
        impact_summary=("program_settings",),
        origin=ProjectMutationOrigin.MANUAL,
        changes=ProjectChangeSet(
            (ProgramSettingsChange(observation.sequence_id, before, after),)
        ),
    )


def no_op_transaction(observation) -> ProjectMutationTransaction:
    settings = observation.candidate.program_settings
    return ProjectMutationTransaction(
        session_id=observation.session_id,
        project_id=observation.project_id,
        sequence_id=observation.sequence_id,
        graph_id=None,
        expected_project_revision=observation.project_revision,
        transaction_id="transaction-no-op",
        name="No-op",
        impact_summary=(),
        origin=ProjectMutationOrigin.MANUAL,
        changes=ProjectChangeSet(
            (ProgramSettingsChange(observation.sequence_id, settings, settings),)
        ),
    )


def add_isolated_track(
    candidate: LegacyV02SequenceProgramCandidate,
    track_id: str,
) -> None:
    candidate.project.edit_timeline(candidate.timeline_id).add_track(
        track_id=track_id,
        name=track_id,
        kind=TrackKind.SUBTITLE,
        metadata={"movix.track": {"kind": "alias-test"}},
    )


def assert_committed(result: ProjectEditResult) -> None:
    assert result.status is ProjectEditStatus.COMMITTED
    assert result.error is None
    assert result.entry_id is not None


def assert_rejected(result: ProjectEditResult) -> None:
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None


def forbid_publication_preparation(
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, int]:
    calls = {"clone": 0, "snapshot": 0}

    def forbidden_clone(_candidate: object) -> object:
        calls["clone"] += 1
        raise AssertionError("stale guard must run before candidate cloning")

    def forbidden_snapshot(_candidate: object) -> object:
        calls["snapshot"] += 1
        raise AssertionError("stale guard must run before snapshot construction")

    monkeypatch.setattr(session_module, "clone_project_candidate", forbidden_clone)
    monkeypatch.setattr(session_module, "project_semantic_snapshot", forbidden_snapshot)
    return calls


def test_initial_observation_is_one_consistent_clean_published_state() -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    observed = session.observe()

    assert observed.session_id == observed.history.session_id == "session-1"
    assert observed.project_id == observed.history.project_id == "project-1"
    assert observed.sequence_id == observed.history.sequence_id == "sequence-1"
    assert observed.history.entries == ()
    assert observed.history.cursor == 0
    assert observed.project_revision == 0
    assert observed.current_snapshot == observed.saved_baseline
    assert observed.dirty is False
    assert observed.state_id == session._published.state_id


def test_execute_undo_redo_publish_all_fields_once_and_revision_once() -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    initial = session.observe()

    result = session.execute(move_transaction(initial, start=Time.seconds(1)))
    assert_committed(result)
    executed = session.observe()
    assert executed.state_id != initial.state_id
    assert executed.project_revision == 1
    assert executed.history.cursor == len(executed.history.entries) == 1
    assert executed.current_snapshot != initial.current_snapshot
    assert executed.saved_baseline == initial.saved_baseline
    assert executed.dirty is True

    assert_committed(session.undo())
    undone = session.observe()
    assert undone.state_id != executed.state_id
    assert undone.project_revision == 2
    assert undone.history.entries == executed.history.entries
    assert undone.history.cursor == 0
    assert undone.current_snapshot == initial.saved_baseline
    assert undone.dirty is False

    assert_committed(session.redo())
    redone = session.observe()
    assert redone.state_id != undone.state_id
    assert redone.project_revision == 3
    assert redone.history.cursor == 1
    assert redone.current_snapshot == executed.current_snapshot
    assert redone.dirty is True


@pytest.mark.parametrize("code", tuple(ProjectEditingErrorCode))
def test_every_typed_prepare_failure_keeps_published_identity(
    monkeypatch: pytest.MonkeyPatch,
    code: ProjectEditingErrorCode,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    before = session.observe()

    def reject_prepare(**_kwargs: object) -> ProjectEditResult:
        return ProjectEditResult(
            status=ProjectEditStatus.REJECTED,
            transaction_id="transaction-move",
            error=ProjectEditingError.from_details(code, "injected"),
        )

    monkeypatch.setattr(session_module, "prepare_project_execute", reject_prepare)
    result = session.execute(move_transaction(before, start=Time.seconds(1)))
    assert_rejected(result)
    after = session.observe()
    assert after.state_id == before.state_id
    assert after.project_revision == before.project_revision
    assert after.history == before.history
    assert after.current_snapshot == before.current_snapshot
    assert after.saved_baseline == before.saved_baseline
    assert after.dirty == before.dirty


@pytest.mark.parametrize(
    ("owner_method", "prepare_name"),
    (("undo", "prepare_project_undo"), ("redo", "prepare_project_redo")),
)
def test_owner_undo_redo_prepare_failure_keeps_complete_published_state(
    monkeypatch: pytest.MonkeyPatch,
    owner_method: str,
    prepare_name: str,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    assert_committed(
        session.execute(move_transaction(session.observe(), start=Time.seconds(1)))
    )
    before = session.observe()

    def reject_prepare(**_kwargs: object) -> ProjectEditResult:
        return ProjectEditResult(
            status=ProjectEditStatus.REJECTED,
            transaction_id="transaction-history-failure",
            error=ProjectEditingError.from_details(
                ProjectEditingErrorCode.HISTORY_CONFLICT,
                "injected history prepare failure",
            ),
        )

    monkeypatch.setattr(session_module, prepare_name, reject_prepare)
    result = getattr(session, owner_method)()
    assert_rejected(result)
    assert result.error.code is ProjectEditingErrorCode.HISTORY_CONFLICT
    after = session.observe()
    assert after.state_id == before.state_id
    assert after.history == before.history
    assert after.project_revision == before.project_revision
    assert after.current_snapshot == before.current_snapshot
    assert after.saved_baseline == before.saved_baseline
    assert after.dirty == before.dirty


def test_no_op_and_cancel_keep_state_identity_revision_and_redo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    before = session.observe()
    no_op = session.execute(no_op_transaction(before))
    assert no_op.status is ProjectEditStatus.NO_OP
    assert session.observe().state_id == before.state_id

    prepared = session.prepare_execute(
        move_transaction(before, start=Time.seconds(1), transaction_id="cancel-me")
    )
    assert isinstance(prepared, PreparedProjectCommit)
    cancelled = session.cancel(prepared)
    assert cancelled.status is ProjectEditStatus.CANCELLED
    assert session.observe().state_id == before.state_id
    with monkeypatch.context() as guard_patch:
        calls = forbid_publication_preparation(guard_patch)
        terminal = session.commit(prepared)
    assert_rejected(terminal)
    assert terminal.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert calls == {"clone": 0, "snapshot": 0}
    assert session.observe().state_id == before.state_id


def test_prepared_commit_is_rejected_across_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a = ProjectSession(candidate=make_candidate(), session_id="session-a")
    b = ProjectSession(candidate=make_candidate(), session_id="session-b")
    prepared = a.prepare_execute(move_transaction(a.observe(), start=Time.seconds(1)))
    assert isinstance(prepared, PreparedProjectCommit)
    before_b = b.observe()
    with monkeypatch.context() as guard_patch:
        calls = forbid_publication_preparation(guard_patch)
        result = b.commit(prepared)
    assert_rejected(result)
    assert result.error.code is ProjectEditingErrorCode.SESSION_STALE
    assert calls == {"clone": 0, "snapshot": 0}
    assert b.observe().state_id == before_b.state_id


def test_another_commit_replaces_base_and_rejects_old_prepared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    base = session.observe()
    first = session.prepare_execute(
        move_transaction(base, start=Time.seconds(1), transaction_id="first")
    )
    second = session.prepare_execute(
        move_transaction(base, start=Time.seconds(2), transaction_id="second")
    )
    assert isinstance(first, PreparedProjectCommit)
    assert isinstance(second, PreparedProjectCommit)
    assert_committed(session.commit(first))
    committed = session.observe()
    with monkeypatch.context() as guard_patch:
        calls = forbid_publication_preparation(guard_patch)
        stale = session.commit(second)
    assert_rejected(stale)
    assert stale.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert calls == {"clone": 0, "snapshot": 0}
    assert session.observe().state_id == committed.state_id


def test_final_guard_rechecks_base_replaced_during_publication_preparation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    base = session.observe()
    winner = session.prepare_execute(
        move_transaction(base, start=Time.seconds(1), transaction_id="winner")
    )
    late = session.prepare_execute(
        move_transaction(base, start=Time.seconds(2), transaction_id="late")
    )
    assert isinstance(winner, PreparedProjectCommit)
    assert isinstance(late, PreparedProjectCommit)
    clone_candidate = session_module.clone_project_candidate
    winner_result: list[ProjectEditResult] = []
    winner_started = False

    def clone_then_replace_base(candidate: object) -> object:
        nonlocal winner_started
        isolated = clone_candidate(candidate)  # type: ignore[arg-type]
        if not winner_started:
            winner_started = True
            winner_result.append(session.commit(winner))
        return isolated

    with monkeypatch.context() as clone_patch:
        clone_patch.setattr(
            session_module,
            "clone_project_candidate",
            clone_then_replace_base,
        )
        result = session.commit(late)
    assert len(winner_result) == 1
    assert_committed(winner_result[0])
    assert_rejected(result)
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    published = session.observe()
    assert published.project_revision == 1
    assert placed(published.candidate).clip.timeline_range.start == Time.seconds(1)


def test_save_replaces_base_and_rejects_old_prepared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    base = session.observe()
    prepared = session.prepare_execute(move_transaction(base, start=Time.seconds(1)))
    assert isinstance(prepared, PreparedProjectCommit)
    saved = session.simulate_save(
        outcome=ProjectSaveSimulationStatus.SAVED,
        expected_state_id=base.state_id,
        expected_project_revision=base.project_revision,
    )
    assert saved.status is ProjectSaveSimulationStatus.SAVED
    after_save = session.observe()
    assert after_save.state_id != base.state_id
    with monkeypatch.context() as guard_patch:
        calls = forbid_publication_preparation(guard_patch)
        stale = session.commit(prepared)
    assert_rejected(stale)
    assert stale.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert calls == {"clone": 0, "snapshot": 0}
    assert session.observe().state_id == after_save.state_id


def test_successful_prepared_commit_is_single_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    prepared = session.prepare_execute(
        move_transaction(session.observe(), start=Time.seconds(1))
    )
    assert isinstance(prepared, PreparedProjectCommit)
    assert_committed(session.commit(prepared))
    committed = session.observe()
    with monkeypatch.context() as guard_patch:
        calls = forbid_publication_preparation(guard_patch)
        repeated = session.commit(prepared)
    assert_rejected(repeated)
    assert repeated.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert repeated.error.details.items
    assert calls == {"clone": 0, "snapshot": 0}
    assert session.observe().state_id == committed.state_id


@pytest.mark.parametrize(
    ("field_name", "wrong_value", "expected_code"),
    (
        ("session_id", "wrong-session", ProjectEditingErrorCode.SESSION_STALE),
        ("base_state_id", "wrong-state", ProjectEditingErrorCode.PROJECT_STALE),
        ("project_id", "wrong-project", ProjectEditingErrorCode.PROJECT_STALE),
        ("sequence_id", "wrong-sequence", ProjectEditingErrorCode.TARGET_STALE),
        ("graph_id", "wrong-graph", ProjectEditingErrorCode.TARGET_STALE),
        ("expected_project_revision", 99, ProjectEditingErrorCode.PROJECT_STALE),
        ("next_project_revision", 99, ProjectEditingErrorCode.PROJECT_STALE),
        ("prepare_id", "wrong-prepare", ProjectEditingErrorCode.INVALID_TRANSACTION),
    ),
)
def test_final_guard_checks_every_exact_identity_without_partial_publication(
    monkeypatch: pytest.MonkeyPatch,
    field_name: str,
    wrong_value: object,
    expected_code: ProjectEditingErrorCode,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    before = session.observe()
    issued = session.prepare_execute(move_transaction(before, start=Time.seconds(1)))
    assert isinstance(issued, PreparedProjectCommit)
    tampered = copy.copy(issued)
    object.__setattr__(tampered, field_name, wrong_value)

    with monkeypatch.context() as guard_patch:
        calls = forbid_publication_preparation(guard_patch)
        result = session.commit(tampered)
    assert_rejected(result)
    assert result.error.code is expected_code
    assert calls == {"clone": 0, "snapshot": 0}
    after = session.observe()
    assert after.state_id == before.state_id
    assert after.current_snapshot == before.current_snapshot
    assert after.history == before.history
    assert after.project_revision == before.project_revision


def test_equal_valued_prepared_copy_fails_python_identity_before_clone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    before = session.observe()
    issued = session.prepare_execute(move_transaction(before, start=Time.seconds(1)))
    assert isinstance(issued, PreparedProjectCommit)
    copied = copy.copy(issued)
    assert copied == issued
    assert copied is not issued

    with monkeypatch.context() as guard_patch:
        calls = forbid_publication_preparation(guard_patch)
        result = session.commit(copied)
    assert_rejected(result)
    assert result.error.code is ProjectEditingErrorCode.INVALID_TRANSACTION
    assert calls == {"clone": 0, "snapshot": 0}
    assert session.observe().state_id == before.state_id


def test_candidate_prepared_and_observation_have_no_writable_owner_aliases() -> None:
    original = make_candidate()
    session = ProjectSession(candidate=original, session_id="session-1")
    initial = session.observe()
    initial_snapshot = initial.current_snapshot

    add_isolated_track(original, "track-original-only")
    assert session.observe().current_snapshot == initial_snapshot

    prepared = session.prepare_execute(move_transaction(initial, start=Time.seconds(1)))
    assert isinstance(prepared, PreparedProjectCommit)
    assert_committed(session.commit(prepared))
    committed = session.observe()
    committed_snapshot = committed.current_snapshot

    add_isolated_track(prepared.next_candidate, "track-prepared-only")
    assert session.observe().current_snapshot == committed_snapshot

    add_isolated_track(committed.candidate, "track-observation-only")
    assert session.observe().current_snapshot == committed_snapshot

    old_observation_snapshot = project_semantic_snapshot(initial.candidate)
    assert_committed(session.undo())
    assert project_semantic_snapshot(initial.candidate) == old_observation_snapshot


def test_mutating_prepared_candidate_before_commit_is_rejected() -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    before = session.observe()
    prepared = session.prepare_execute(move_transaction(before, start=Time.seconds(1)))
    assert isinstance(prepared, PreparedProjectCommit)
    add_isolated_track(prepared.next_candidate, "track-tampered")
    result = session.commit(prepared)
    assert_rejected(result)
    assert result.error.code is ProjectEditingErrorCode.INVALID_TRANSACTION
    after = session.observe()
    assert after.state_id == before.state_id
    assert after.history == before.history
    assert after.project_revision == before.project_revision
    assert after.current_snapshot == before.current_snapshot
    assert after.saved_baseline == before.saved_baseline
    assert after.dirty == before.dirty


def test_live_prepared_clone_failure_is_transaction_failed_and_not_consumed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    before = session.observe()
    prepared = session.prepare_execute(move_transaction(before, start=Time.seconds(1)))
    assert isinstance(prepared, PreparedProjectCommit)

    def fail_clone(_candidate: object) -> object:
        raise ValueError("injected clone failure")

    with monkeypatch.context() as clone_patch:
        clone_patch.setattr(session_module, "clone_project_candidate", fail_clone)
        result = session.commit(prepared)
    assert_rejected(result)
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    unchanged = session.observe()
    assert unchanged.state_id == before.state_id
    assert unchanged.history == before.history
    assert unchanged.project_revision == before.project_revision
    assert unchanged.saved_baseline == before.saved_baseline
    assert unchanged.dirty == before.dirty
    assert_committed(session.commit(prepared))


def test_observer_runs_after_commit_and_exception_cannot_change_committed_result() -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    seen: list[tuple[str, str]] = []

    def observer(invalidation) -> None:
        fresh = session.observe()
        seen.append((invalidation.state_id, fresh.state_id))
        raise RuntimeError("observer failure")

    result = session.execute(
        move_transaction(session.observe(), start=Time.seconds(1)),
        observer=observer,
    )
    assert_committed(result)
    assert seen and seen[0][0] == seen[0][1] == session.observe().state_id


def test_observer_can_reenter_fresh_observe_without_deadlock() -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    seen: list[int] = []

    def observer(_invalidation) -> None:
        seen.append(session.observe().project_revision)

    result = session.execute(
        move_transaction(session.observe(), start=Time.seconds(1)),
        observer=observer,
    )
    assert_committed(result)
    assert seen == [1]


def test_two_sessions_keep_project_history_revision_baseline_and_dirty_isolated() -> None:
    source = make_candidate()
    a = ProjectSession(candidate=source, session_id="session-a")
    b = ProjectSession(candidate=source, session_id="session-b")
    before_b = b.observe()

    assert_committed(a.execute(move_transaction(a.observe(), start=Time.seconds(1))))
    after_a = a.observe()
    after_b = b.observe()
    assert after_a.project_revision == 1
    assert after_a.history.cursor == 1
    assert after_a.dirty is True
    assert after_b.state_id == before_b.state_id
    assert after_b.project_revision == 0
    assert after_b.history.entries == ()
    assert after_b.current_snapshot == before_b.current_snapshot
    assert after_b.saved_baseline == before_b.saved_baseline
    assert after_b.dirty is False


def test_save_success_keeps_history_revision_and_refreshes_identity_baseline_dirty() -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    assert_committed(
        session.execute(move_transaction(session.observe(), start=Time.seconds(1)))
    )
    before = session.observe()
    saved = session.simulate_save(
        outcome=ProjectSaveSimulationStatus.SAVED,
        expected_state_id=before.state_id,
        expected_project_revision=before.project_revision,
    )
    after = session.observe()
    assert saved.status is ProjectSaveSimulationStatus.SAVED
    assert after.state_id != before.state_id
    assert after.history == before.history
    assert after.project_revision == before.project_revision == 1
    assert after.current_snapshot == before.current_snapshot
    assert after.saved_baseline == after.current_snapshot
    assert after.dirty is False


def test_save_failure_cancel_and_stale_keep_project_history_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    assert_committed(
        session.execute(move_transaction(session.observe(), start=Time.seconds(1)))
    )
    before = session.observe()
    for outcome in (
        ProjectSaveSimulationStatus.FAILED,
        ProjectSaveSimulationStatus.CANCELLED,
    ):
        result = session.simulate_save(
            outcome=outcome,
            expected_state_id=before.state_id,
            expected_project_revision=before.project_revision,
        )
        assert result.status is outcome
        assert session.observe().state_id == before.state_id
    with monkeypatch.context() as guard_patch:
        calls = forbid_publication_preparation(guard_patch)
        stale = session.simulate_save(
            outcome=ProjectSaveSimulationStatus.SAVED,
            expected_state_id="stale-state",
            expected_project_revision=before.project_revision,
        )
    assert stale.status is ProjectSaveSimulationStatus.STALE
    assert calls == {"clone": 0, "snapshot": 0}
    after = session.observe()
    assert after.state_id == before.state_id
    assert after.history == before.history
    assert after.current_snapshot == before.current_snapshot
    assert after.saved_baseline == before.saved_baseline
    assert after.dirty == before.dirty
    assert after.project_revision == before.project_revision


def test_save_baseline_controls_dirty_across_undo_redo() -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    assert_committed(
        session.execute(move_transaction(session.observe(), start=Time.seconds(1)))
    )
    edited = session.observe()
    session.simulate_save(
        outcome=ProjectSaveSimulationStatus.SAVED,
        expected_state_id=edited.state_id,
        expected_project_revision=edited.project_revision,
    )
    assert session.observe().dirty is False
    assert_committed(session.undo())
    assert session.observe().dirty is True
    assert_committed(session.redo())
    assert session.observe().dirty is False


def test_reopen_is_fresh_isolated_empty_revision_zero_and_clean() -> None:
    old = ProjectSession(candidate=make_candidate(), session_id="session-old")
    assert_committed(old.execute(move_transaction(old.observe(), start=Time.seconds(1))))
    candidate = old.observe().candidate
    reopened = ProjectSession.reopen(candidate=candidate, session_id="session-new")
    observed = reopened.observe()
    assert observed.session_id == "session-new"
    assert observed.history.entries == ()
    assert observed.history.cursor == 0
    assert observed.project_revision == 0
    assert observed.current_snapshot == observed.saved_baseline
    assert observed.dirty is False
    add_isolated_track(candidate, "track-reopen-input")
    assert reopened.observe().current_snapshot == observed.current_snapshot


class RevisionOwnerFake:
    def __init__(self) -> None:
        self.session_revision = 0
        self.tab_revision = 0
        self.workspace_revision = 0

    def project_committed(self) -> None:
        self.session_revision += 1
        self.tab_revision += 1

    def save_succeeded(self, *, workspace_observation_changed: bool) -> None:
        self.session_revision += 1
        self.tab_revision += 1
        if workspace_observation_changed:
            self.workspace_revision += 1

    def save_failed(
        self,
        *,
        error_observation_changed: bool,
        workspace_observation_changed: bool,
    ) -> None:
        if error_observation_changed:
            self.session_revision += 1
            self.tab_revision += 1
        if workspace_observation_changed:
            self.workspace_revision += 1


def test_revision_handoff_fake_preserves_accepted_owner_rules() -> None:
    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    revisions = RevisionOwnerFake()
    assert_committed(
        session.execute(move_transaction(session.observe(), start=Time.seconds(1)))
    )
    revisions.project_committed()
    assert (revisions.session_revision, revisions.tab_revision) == (1, 1)
    assert revisions.workspace_revision == 0

    before_save = session.observe()
    saved = session.simulate_save(
        outcome=ProjectSaveSimulationStatus.SAVED,
        expected_state_id=before_save.state_id,
        expected_project_revision=before_save.project_revision,
    )
    assert saved.status is ProjectSaveSimulationStatus.SAVED
    revisions.save_succeeded(workspace_observation_changed=False)
    assert session.observe().project_revision == 1
    assert revisions.workspace_revision == 0
    revisions.save_succeeded(workspace_observation_changed=True)
    assert revisions.workspace_revision == 1

    project_layer = session.observe()
    revisions.save_failed(
        error_observation_changed=True,
        workspace_observation_changed=False,
    )
    assert session.observe().state_id == project_layer.state_id
    assert revisions.session_revision == 4
    assert revisions.tab_revision == 4
    assert revisions.workspace_revision == 1


def test_h3_works_when_all_project_json_entry_points_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidate = make_candidate()

    def forbidden_json(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("H3 must not use Project JSON copying")

    for name in ("to_dict", "from_dict", "save_json", "load_json"):
        monkeypatch.setattr(Project, name, forbidden_json)
    session = ProjectSession(candidate=candidate, session_id="session-1")
    assert_committed(
        session.execute(move_transaction(session.observe(), start=Time.seconds(1)))
    )
    edited = session.observe()
    assert session.simulate_save(
        outcome=ProjectSaveSimulationStatus.SAVED,
        expected_state_id=edited.state_id,
        expected_project_revision=edited.project_revision,
    ).status is ProjectSaveSimulationStatus.SAVED
    assert ProjectSession.reopen(
        candidate=session.observe().candidate,
        session_id="session-2",
    ).observe().dirty is False


@pytest.mark.parametrize(
    "variant",
    (
        {"project_label": "changed"},
        {"sequence_name": "Changed Program"},
        {"asset_uri": "media/other.mp4"},
        {"stream_label": "changed-stream"},
        {"binding_index": 4},
        {"rotation": 180},
        {"text_start": Time.frames(1, FrameRate(25, 1))},
        {"canvas_width": 1_080},
        {"conform": ConformPolicy.NONE},
    ),
)
def test_complete_snapshot_detects_every_major_persistent_semantic_family(
    variant: dict[str, object],
) -> None:
    baseline = project_semantic_snapshot(make_candidate())
    changed = project_semantic_snapshot(make_candidate(**variant))  # type: ignore[arg-type]
    assert changed != baseline


def test_snapshot_is_deeply_immutable_and_contains_no_project_alias() -> None:
    snapshot = project_semantic_snapshot(make_candidate())
    assert isinstance(snapshot, ProjectSemanticSnapshot)

    def walk(value: object) -> None:
        assert not isinstance(value, (dict, list, Project))
        if is_dataclass(value):
            for field in fields(value):
                walk(getattr(value, field.name))
        elif isinstance(value, tuple):
            for item in value:
                walk(item)

    walk(snapshot)


def test_private_api_dependencies_and_platform_resource_shapes() -> None:
    assert (len(core.__all__), len(set(core.__all__))) == (40, 40)
    assert (len(editing.__all__), len(set(editing.__all__))) == (21, 21)
    assert (len(app.__all__), len(set(app.__all__))) == (105, 105)
    for name in (
        "ProjectSession",
        "ProjectSessionObservation",
        "ProjectSemanticSnapshot",
        "ProjectSaveSimulationResult",
    ):
        assert name not in editing.__all__
        assert not hasattr(editing, name)

    editing_root = Path("src/movix/editing")
    for source_path in editing_root.glob("*.py"):
        source = source_path.read_text(encoding="utf-8")
        assert "PySide" not in source
        assert "PyAV" not in source
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("movix."):
                    assert node.module == "movix.core" or node.module.startswith(
                        "movix.core."
                    )

    session = ProjectSession(candidate=make_candidate(), session_id="session-1")
    prepared = session.prepare_execute(
        move_transaction(session.observe(), start=Time.seconds(1))
    )
    assert isinstance(prepared, PreparedProjectCommit)

    seen: set[int] = set()

    def scan(value: object) -> None:
        marker = id(value)
        if marker in seen:
            return
        seen.add(marker)
        assert not isinstance(value, (io.IOBase, Thread, Future))
        assert "PySide" not in type(value).__module__
        assert not type(value).__module__.startswith("av")
        if isinstance(value, Mapping):
            for key, item in value.items():
                scan(key)
                scan(item)
        elif isinstance(value, (tuple, list, set, frozenset)):
            for item in value:
                scan(item)
        elif is_dataclass(value):
            for field in fields(value):
                item = getattr(value, field.name)
                assert not callable(item)
                scan(item)
        elif isinstance(value, Project):
            for item in value.__dict__.values():
                scan(item)

    scan(session._published)
    scan(prepared)
    scan(prepared.next_history.entries[0])
