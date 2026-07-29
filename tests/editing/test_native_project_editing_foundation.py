from __future__ import annotations

import ast
import importlib
import inspect
from dataclasses import FrozenInstanceError, fields, replace
from fractions import Fraction
from pathlib import Path

import pytest

import movix.editing._project_session as h3_session_module
import movix.editing.project_edits as project_edits_module
from movix.core import (
    AudioStream,
    ConformPolicy,
    FrameRate,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._legacy_v02_materialization import (
    LegacyV02SequenceProgramCandidate,
    materialize_legacy_v02_sequence_program_candidate,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.editing import __all__ as editing_public_names
from movix.editing._project_history import (
    ProgramSettingsChange,
    ProjectEditingError as InternalEditingError,
    ProjectEditingErrorCode as InternalErrorCode,
    ProjectEditResult as InternalEditResult,
    ProjectEditStatus as InternalEditStatus,
    ProjectMutationOrigin as InternalMutationOrigin,
    TimelineGraphChange,
)
from movix.editing._project_session import (
    ProjectSaveSimulationStatus,
    ProjectSession,
)
from movix.editing.project_edits import (
    DeleteClipEdit,
    MoveClipEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    ReplaceProgramSettingsEdit,
    SplitClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
)
from movix.editing.project_history import (
    ProjectHistoryItemMetadata,
    ProjectHistoryObservation,
    ProjectMutationOrigin,
)
from movix.editing.project_result import (
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
)
from movix.editing.project_session import (
    ProjectEditObservation,
    ProjectEditSession,
    ProjectEditVersion,
    _bind_project_edit_session,
    _public_result,
)


NPE_NAMES = {
    "ProjectEditSession",
    "ProjectEditVersion",
    "ProjectEditObservation",
    "ProjectEditRequest",
    "ProjectEditOperation",
    "MoveClipEdit",
    "TrimClipStartEdit",
    "TrimClipEndEdit",
    "DeleteClipEdit",
    "SplitClipEdit",
    "ReplaceProgramSettingsEdit",
    "ProjectEditResult",
    "ProjectEditStatus",
    "ProjectEditingError",
    "ProjectEditingErrorCode",
    "ProjectHistoryObservation",
    "ProjectHistoryItemMetadata",
    "ProjectMutationOrigin",
}


def make_candidate() -> LegacyV02SequenceProgramCandidate:
    rate = FrameRate(25, 1)
    project = Project.create(name="Candidate", project_id="project-1")
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        uri="media/camera.mp4",
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(30),
                frame_rate=rate,
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(30),
                sample_rate=48_000,
            ),
        ),
    )
    timeline = project.create_timeline(
        timeline_id="timeline-1",
        name="Program Graph",
        edit_rate=rate,
    )
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.VIDEO,
    )
    audio_track = editor.add_track(
        track_id="track-a1",
        name="A1",
        kind=TrackKind.AUDIO,
    )
    subtitle_track = editor.add_track(
        track_id="track-s1",
        name="S1",
        kind=TrackKind.SUBTITLE,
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
    )
    editor.insert_text_clip(
        track_id=subtitle_track.id,
        text="Caption",
        timeline_range=TimeRange(Time.zero(), Time.seconds(4)),
        name="Caption",
        clip_id="clip-text",
    )
    project.set_main_timeline(timeline.id)
    return materialize_legacy_v02_sequence_program_candidate(
        legacy_project=project,
        sequence_id="sequence-1",
        sequence_name="Program",
        timeline_id=timeline.id,
        program_settings=ProgramSettings(
            edit_rate=rate,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )


def make_session() -> ProjectSession:
    return ProjectSession(candidate=make_candidate(), session_id="session-1")


def request(
    session: ProjectSession,
    *operations: ProjectEditOperation,
    transaction_id: str | None = None,
) -> ProjectEditRequest:
    return ProjectEditRequest(
        expected=session.editing.observe().version,
        operations=operations,
        name="Native Project edit",
        impact_summary=("program",),
        transaction_id=transaction_id,
    )


def clip_start(session: ProjectSession, clip_id: str) -> Time:
    timeline = session.observe().candidate.project.get_timeline("timeline-1")
    return timeline.get_item(clip_id).timeline_range.start


def make_session_with_adjacent_history_entry(replay_name: str) -> ProjectSession:
    if replay_name not in {"undo", "redo"}:
        raise ValueError("replay_name must be undo or redo")
    owner = make_session()
    assert owner.editing.execute(
        request(
            owner,
            MoveClipEdit("clip-text", Time.seconds(6)),
            transaction_id="transaction-history-base",
        )
    ).status is ProjectEditStatus.COMMITTED
    if replay_name == "redo":
        assert owner.editing.undo(
            expected=owner.editing.observe().version,
        ).status is ProjectEditStatus.COMMITTED
    return owner


def test_candidate_shapes_have_exact_owner_modules_signatures_and_immutability() -> None:
    assert ProjectEditVersion.__module__ == "movix.editing.project_session"
    assert ProjectEditObservation.__module__ == "movix.editing.project_session"
    assert ProjectEditSession.__module__ == "movix.editing.project_session"
    assert ProjectEditRequest.__module__ == "movix.editing.project_edits"
    assert ProjectEditingError.__module__ == "movix.editing.project_result"
    assert ProjectHistoryObservation.__module__ == "movix.editing.project_history"
    assert ProjectMutationOrigin.__module__ == "movix.editing.project_history"
    assert InternalMutationOrigin is ProjectMutationOrigin

    assert tuple(field.name for field in fields(ProjectEditVersion)) == (
        "session_id",
        "project_id",
        "sequence_id",
        "graph_id",
        "project_revision",
    )
    assert tuple(field.name for field in fields(ProjectEditRequest)) == (
        "expected",
        "operations",
        "name",
        "impact_summary",
        "origin",
        "transaction_id",
    )
    assert tuple(field.name for field in fields(ProjectEditResult)) == (
        "status",
        "observation",
        "transaction_id",
        "entry_id",
        "error",
    )
    assert str(inspect.signature(ProjectEditSession.undo)) == (
        "(self, *, expected: 'ProjectEditVersion') -> 'ProjectEditResult'"
    )
    assert str(inspect.signature(ProjectEditSession.redo)) == (
        "(self, *, expected: 'ProjectEditVersion') -> 'ProjectEditResult'"
    )
    assert ProjectEditOperation == (
        MoveClipEdit
        | TrimClipStartEdit
        | TrimClipEndEdit
        | DeleteClipEdit
        | SplitClipEdit
        | ReplaceProgramSettingsEdit
    )

    version = ProjectEditVersion(
        "session-1",
        "project-1",
        "sequence-1",
        "timeline-1",
        0,
    )
    with pytest.raises(FrozenInstanceError):
        version.project_revision = 1  # type: ignore[misc]
    with pytest.raises(TypeError):
        ProjectEditSession()


@pytest.mark.parametrize(
    ("factory", "error"),
    [
        (lambda: MoveClipEdit("", Time.zero()), ValueError),
        (lambda: TrimClipStartEdit("clip", object()), TypeError),
        (lambda: TrimClipEndEdit("clip", object()), TypeError),
        (lambda: DeleteClipEdit(1), TypeError),
        (lambda: SplitClipEdit("clip", object()), TypeError),
        (lambda: ReplaceProgramSettingsEdit(object()), TypeError),
    ],
)
def test_operation_dto_validation(factory, error: type[Exception]) -> None:
    with pytest.raises(error):
        factory()


def test_request_history_result_and_error_validation_and_defensive_details() -> None:
    session = make_session()
    observation = session.editing.observe()
    with pytest.raises(ValueError):
        ProjectEditRequest(observation.version, (), "Empty")
    with pytest.raises(TypeError):
        ProjectEditRequest(observation.version, [], "Wrong")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ProjectEditRequest(
            observation.version,
            (DeleteClipEdit("clip-text"),),
            "   ",
        )
    with pytest.raises(ValueError):
        ProjectHistoryObservation(
            "session-1",
            "project-1",
            "sequence-1",
            0,
            1,
            False,
            True,
            None,
            None,
        )

    source = {"nested": [{"value": 1}]}
    error = ProjectEditingError(
        ProjectEditingErrorCode.TRANSACTION_FAILED,
        "failed",
        details=source,
        cause_code="invalid_time",
        cause_path="timeline",
    )
    source["nested"][0]["value"] = 2
    first = error.details
    first["nested"][0]["value"] = 3  # type: ignore[index]
    assert error.details == {"nested": [{"value": 1}]}
    assert error.cause_code == "invalid_time"
    assert error.cause_path == "timeline"
    with pytest.raises(ValueError):
        ProjectEditingError(
            ProjectEditingErrorCode.TRANSACTION_FAILED,
            "failed",
            details={"bad": float("nan")},
        )

    with pytest.raises(ValueError):
        ProjectEditResult(ProjectEditStatus.NO_OP, observation)
    with pytest.raises(ValueError):
        ProjectEditResult(
            ProjectEditStatus.REJECTED,
            observation,
            transaction_id="transaction-1",
        )


def test_h3_owner_returns_one_stable_bound_facade_with_only_a_port_reference() -> None:
    owner = make_session()
    editing = owner.editing
    assert owner.editing is editing
    assert isinstance(editing, ProjectEditSession)
    assert editing.session_id == owner.session_id
    assert type(editing).__slots__ == ("_port",)
    assert not hasattr(editing, "__dict__")
    forbidden = {
        "project",
        "candidate",
        "history",
        "cursor",
        "revision",
        "baseline",
        "dirty",
        "observation",
        "terminal_observation",
    }
    assert forbidden.isdisjoint(type(editing).__slots__)


def test_lightweight_editing_projection_does_not_clone_or_snapshot_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_session()
    calls = {"clone": 0, "snapshot": 0}

    def forbidden_clone(_candidate: object) -> object:
        calls["clone"] += 1
        raise AssertionError("lightweight editing observation must not clone candidate")

    def forbidden_snapshot(_candidate: object) -> object:
        calls["snapshot"] += 1
        raise AssertionError("lightweight editing observation must not snapshot candidate")

    monkeypatch.setattr(h3_session_module, "clone_project_candidate", forbidden_clone)
    monkeypatch.setattr(
        h3_session_module,
        "project_semantic_snapshot",
        forbidden_snapshot,
    )

    observation = owner.editing.observe()
    assert observation.version == ProjectEditVersion(
        "session-1",
        "project-1",
        "sequence-1",
        "timeline-1",
        0,
    )
    assert observation.history.entry_count == observation.history.cursor == 0
    assert owner.editing.session_id == "session-1"
    assert owner.editing.project_id == "project-1"
    assert owner.editing.sequence_id == "sequence-1"
    assert owner.editing.graph_id == "timeline-1"
    assert calls == {"clone": 0, "snapshot": 0}

    lightweight = owner._observe_editing_state()
    assert not hasattr(lightweight, "candidate")
    assert not hasattr(lightweight, "project")
    assert not hasattr(lightweight, "current_snapshot")
    assert not hasattr(lightweight, "saved_baseline")
    with pytest.raises(FrozenInstanceError):
        lightweight.project_revision = 1  # type: ignore[misc]


@pytest.mark.parametrize(
    ("field_name", "value", "code"),
    [
        ("session_id", "wrong-session", ProjectEditingErrorCode.SESSION_STALE),
        ("project_id", "wrong-project", ProjectEditingErrorCode.PROJECT_STALE),
        ("sequence_id", "wrong-sequence", ProjectEditingErrorCode.TARGET_STALE),
        ("graph_id", "wrong-graph", ProjectEditingErrorCode.TARGET_STALE),
        ("project_revision", 99, ProjectEditingErrorCode.PROJECT_STALE),
    ],
)
def test_execute_stale_gate_precedes_all_candidate_clones(
    monkeypatch: pytest.MonkeyPatch,
    field_name: str,
    value: object,
    code: ProjectEditingErrorCode,
) -> None:
    owner = make_session()
    expected = replace(owner.editing.observe().version, **{field_name: value})
    calls = {"h3": 0, "builder": 0}

    def forbidden_h3_clone(_candidate: object) -> object:
        calls["h3"] += 1
        raise AssertionError("H3 candidate clone must follow stale gate")

    def forbidden_builder_clone(_candidate: object) -> object:
        calls["builder"] += 1
        raise AssertionError("intent builder clone must follow stale gate")

    monkeypatch.setattr(
        h3_session_module,
        "clone_project_candidate",
        forbidden_h3_clone,
    )
    monkeypatch.setattr(
        project_edits_module,
        "clone_project_candidate",
        forbidden_builder_clone,
    )

    result = owner.editing.execute(
        ProjectEditRequest(
            expected,
            (DeleteClipEdit("clip-text"),),
            "Stale request",
            transaction_id="transaction-stale-gate",
        )
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None and result.error.code is code
    assert result.observation == owner.editing.observe()
    assert calls == {"h3": 0, "builder": 0}


def test_stale_undo_redo_gate_precedes_candidate_clone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_session()
    current = owner.editing.observe()
    calls = {"h3": 0, "builder": 0}

    def forbidden_h3_clone(_candidate: object) -> object:
        calls["h3"] += 1
        raise AssertionError("stale history request must not clone H3 candidate")

    def forbidden_builder_clone(_candidate: object) -> object:
        calls["builder"] += 1
        raise AssertionError("stale history request must not enter intent builder")

    monkeypatch.setattr(
        h3_session_module,
        "clone_project_candidate",
        forbidden_h3_clone,
    )
    monkeypatch.setattr(
        project_edits_module,
        "clone_project_candidate",
        forbidden_builder_clone,
    )

    undo = owner.editing.undo(
        expected=replace(current.version, session_id="wrong-session")
    )
    redo = owner.editing.redo(
        expected=replace(current.version, graph_id="wrong-graph")
    )
    assert undo.error is not None
    assert undo.error.code is ProjectEditingErrorCode.SESSION_STALE
    assert redo.error is not None
    assert redo.error.code is ProjectEditingErrorCode.TARGET_STALE
    assert undo.observation == redo.observation == owner.editing.observe()
    assert calls == {"h3": 0, "builder": 0}


def test_legal_execute_clones_only_after_gate_and_still_commits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_session()
    original_h3_clone = h3_session_module.clone_project_candidate
    original_builder_clone = project_edits_module.clone_project_candidate
    calls = {"h3": 0, "builder": 0}

    def counted_h3_clone(candidate):
        calls["h3"] += 1
        return original_h3_clone(candidate)

    def counted_builder_clone(candidate):
        calls["builder"] += 1
        return original_builder_clone(candidate)

    monkeypatch.setattr(
        h3_session_module,
        "clone_project_candidate",
        counted_h3_clone,
    )
    monkeypatch.setattr(
        project_edits_module,
        "clone_project_candidate",
        counted_builder_clone,
    )

    result = owner.editing.execute(
        request(
            owner,
            MoveClipEdit("clip-text", Time.seconds(6)),
            transaction_id="transaction-after-gate",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert result.observation.version.project_revision == 1
    assert calls["h3"] >= 2
    assert calls["builder"] == 1
    assert clip_start(owner, "clip-text") == Time.seconds(6)


def test_execute_rejects_save_after_transaction_builder_without_editing_effects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_session()
    before = owner.observe()
    expected = owner.editing.observe().version
    build_transaction = project_edits_module._build_project_mutation_transaction
    saved_state_ids: list[str] = []

    def build_then_save(**kwargs):
        transaction = build_transaction(**kwargs)
        saved = owner.simulate_save(
            outcome=ProjectSaveSimulationStatus.SAVED,
            expected_state_id=before.state_id,
            expected_project_revision=before.project_revision,
        )
        assert saved.status is ProjectSaveSimulationStatus.SAVED
        assert saved.project_revision == before.project_revision
        saved_state_ids.append(saved.state_id)
        return transaction

    monkeypatch.setattr(
        project_edits_module,
        "_build_project_mutation_transaction",
        build_then_save,
    )

    result = owner.editing.execute(
        ProjectEditRequest(
            expected,
            (MoveClipEdit("clip-text", Time.seconds(6)),),
            "Save after builder",
            transaction_id="transaction-save-after-builder",
        )
    )
    after = owner.observe()
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert result.observation == owner.editing.observe()
    assert saved_state_ids == [after.state_id]
    assert after.state_id != before.state_id
    assert after.current_snapshot == before.current_snapshot
    assert after.history == before.history
    assert after.history.cursor == before.history.cursor == 0
    assert after.project_revision == before.project_revision == 0
    assert clip_start(owner, "clip-text") == Time.zero()


@pytest.mark.parametrize(
    ("replay_name", "owner_method_name"),
    [
        ("undo", "_undo_editing_for_exact_state"),
        ("redo", "_redo_editing_for_exact_state"),
    ],
)
def test_history_replay_rejects_save_between_light_gate_and_h2_prepare(
    monkeypatch: pytest.MonkeyPatch,
    replay_name: str,
    owner_method_name: str,
) -> None:
    owner = make_session_with_adjacent_history_entry(replay_name)

    before = owner.observe()
    editing_before = owner.editing.observe()
    expected = editing_before.version
    adjacent = (
        editing_before.history.next_undo
        if replay_name == "undo"
        else editing_before.history.next_redo
    )
    assert adjacent is not None
    expected_transaction_id = adjacent.transaction_id
    before_clip_start = clip_start(owner, "clip-text")
    owner_method = getattr(ProjectSession, owner_method_name)
    save_calls = 0

    def save_before_exact_replay(
        self,
        *,
        expected_state_id,
        transaction_id,
    ):
        nonlocal save_calls
        save_calls += 1
        assert self is owner
        assert transaction_id == expected_transaction_id
        saved = self.simulate_save(
            outcome=ProjectSaveSimulationStatus.SAVED,
            expected_state_id=expected_state_id,
            expected_project_revision=before.project_revision,
        )
        assert saved.status is ProjectSaveSimulationStatus.SAVED
        assert saved.project_revision == before.project_revision
        return owner_method(
            self,
            expected_state_id=expected_state_id,
            transaction_id=transaction_id,
        )

    monkeypatch.setattr(
        ProjectSession,
        owner_method_name,
        save_before_exact_replay,
    )

    result = getattr(owner.editing, replay_name)(expected=expected)
    after = owner.observe()
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert result.transaction_id == expected_transaction_id
    assert result.observation == owner.editing.observe()
    assert save_calls == 1
    assert after.state_id != before.state_id
    assert after.current_snapshot == before.current_snapshot
    assert after.history == before.history
    assert after.history.cursor == before.history.cursor
    assert after.project_revision == before.project_revision
    assert clip_start(owner, "clip-text") == before_clip_start


@pytest.mark.parametrize(
    ("replay_name", "prepare_name"),
    [
        ("undo", "prepare_project_undo"),
        ("redo", "prepare_project_redo"),
    ],
)
def test_history_replay_preserves_transaction_when_save_occurs_during_h2_prepare(
    monkeypatch: pytest.MonkeyPatch,
    replay_name: str,
    prepare_name: str,
) -> None:
    owner = make_session_with_adjacent_history_entry(replay_name)
    before = owner.observe()
    editing_before = owner.editing.observe()
    adjacent = (
        editing_before.history.next_undo
        if replay_name == "undo"
        else editing_before.history.next_redo
    )
    assert adjacent is not None
    prepare_replay = getattr(h3_session_module, prepare_name)
    save_calls = 0

    def prepare_while_saving(**kwargs):
        nonlocal save_calls
        save_calls += 1
        saved = owner.simulate_save(
            outcome=ProjectSaveSimulationStatus.SAVED,
            expected_state_id=kwargs["base_state_id"],
            expected_project_revision=kwargs["project_revision"],
        )
        assert saved.status is ProjectSaveSimulationStatus.SAVED
        return prepare_replay(**kwargs)

    monkeypatch.setattr(h3_session_module, prepare_name, prepare_while_saving)

    result = getattr(owner.editing, replay_name)(expected=editing_before.version)
    after = owner.observe()
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert result.transaction_id == adjacent.transaction_id
    assert result.observation == owner.editing.observe()
    assert save_calls == 1
    assert after.state_id != before.state_id
    assert after.current_snapshot == before.current_snapshot
    assert after.history == before.history
    assert after.history.cursor == before.history.cursor
    assert after.project_revision == before.project_revision


@pytest.mark.parametrize("replay_name", ["undo", "redo"])
def test_history_replay_final_guard_preserves_known_transaction_id(
    monkeypatch: pytest.MonkeyPatch,
    replay_name: str,
) -> None:
    owner = make_session_with_adjacent_history_entry(replay_name)
    before = owner.observe()
    editing_before = owner.editing.observe()
    adjacent = (
        editing_before.history.next_undo
        if replay_name == "undo"
        else editing_before.history.next_redo
    )
    assert adjacent is not None
    prepare_publication = ProjectSession._prepare_publication
    save_calls = 0

    def prepare_publication_then_save(self, prepared):
        nonlocal save_calls
        publication = prepare_publication(self, prepared)
        save_calls += 1
        saved = self.simulate_save(
            outcome=ProjectSaveSimulationStatus.SAVED,
            expected_state_id=prepared.base_state_id,
            expected_project_revision=prepared.expected_project_revision,
        )
        assert saved.status is ProjectSaveSimulationStatus.SAVED
        return publication

    monkeypatch.setattr(
        ProjectSession,
        "_prepare_publication",
        prepare_publication_then_save,
    )

    result = getattr(owner.editing, replay_name)(expected=editing_before.version)
    after = owner.observe()
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert result.transaction_id == adjacent.transaction_id
    assert result.observation == owner.editing.observe()
    assert save_calls == 1
    assert after.state_id != before.state_id
    assert after.current_snapshot == before.current_snapshot
    assert after.history == before.history
    assert after.history.cursor == before.history.cursor
    assert after.project_revision == before.project_revision


@pytest.mark.parametrize("replay_name", ["undo", "redo"])
def test_initial_history_stale_preserves_adjacent_transaction_id(
    replay_name: str,
) -> None:
    owner = make_session_with_adjacent_history_entry(replay_name)
    observation = owner.editing.observe()
    adjacent = (
        observation.history.next_undo
        if replay_name == "undo"
        else observation.history.next_redo
    )
    assert adjacent is not None

    result = getattr(owner.editing, replay_name)(
        expected=replace(
            observation.version,
            project_revision=observation.version.project_revision + 1,
        )
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert result.transaction_id == adjacent.transaction_id
    assert result.observation == owner.editing.observe()


def test_execute_final_guard_rejects_save_during_h2_prepare_without_owner_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_session()
    before = owner.observe()
    expected = owner.editing.observe().version
    prepare_execute = h3_session_module.prepare_project_execute
    save_calls = 0

    def prepare_while_saving(**kwargs):
        nonlocal save_calls
        save_calls += 1
        saved = owner.simulate_save(
            outcome=ProjectSaveSimulationStatus.SAVED,
            expected_state_id=kwargs["base_state_id"],
            expected_project_revision=kwargs["project_revision"],
        )
        assert saved.status is ProjectSaveSimulationStatus.SAVED
        return prepare_execute(**kwargs)

    monkeypatch.setattr(
        h3_session_module,
        "prepare_project_execute",
        prepare_while_saving,
    )

    result = owner.editing.execute(
        ProjectEditRequest(
            expected,
            (MoveClipEdit("clip-text", Time.seconds(6)),),
            "Save during H2 prepare",
            transaction_id="transaction-save-during-prepare",
        )
    )
    after = owner.observe()
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert result.observation == owner.editing.observe()
    assert save_calls == 1
    assert after.state_id != before.state_id
    assert after.current_snapshot == before.current_snapshot
    assert after.history == before.history
    assert after.history.cursor == before.history.cursor == 0
    assert after.project_revision == before.project_revision == 0
    assert clip_start(owner, "clip-text") == Time.zero()


class _ObservationPort:
    def __init__(self, observations: list[ProjectEditObservation]) -> None:
        self.observations = observations
        self.index = 0

    @property
    def session_id(self) -> str:
        return self.observations[-1].version.session_id

    @property
    def project_id(self) -> str:
        return self.observations[-1].version.project_id

    @property
    def sequence_id(self) -> str:
        return self.observations[-1].version.sequence_id

    @property
    def graph_id(self) -> str:
        return self.observations[-1].version.graph_id

    def observe_editing(self) -> ProjectEditObservation:
        value = self.observations[min(self.index, len(self.observations) - 1)]
        self.index += 1
        return value

    def execute_editing(self, request: ProjectEditRequest) -> ProjectEditResult:
        raise AssertionError("unused")

    def undo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        raise AssertionError("unused")

    def redo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        raise AssertionError("unused")


def test_repeated_observation_reads_owner_port_and_facade_does_not_cache() -> None:
    first = make_session().editing.observe()
    second = replace(
        first,
        version=replace(first.version, project_revision=1),
    )
    port = _ObservationPort([first, second])
    editing = _bind_project_edit_session(port)
    assert editing.observe() is first
    assert editing.observe() is second
    assert type(editing).__slots__ == ("_port",)


@pytest.mark.parametrize(
    ("operation", "expected_change_type"),
    [
        (MoveClipEdit("clip-text", Time.seconds(6)), TimelineGraphChange),
        (TrimClipStartEdit("clip-text", Time.seconds(1)), TimelineGraphChange),
        (TrimClipEndEdit("clip-text", Time.seconds(3)), TimelineGraphChange),
        (DeleteClipEdit("clip-text"), TimelineGraphChange),
        (SplitClipEdit("clip-text", Time.seconds(2)), TimelineGraphChange),
        (
            ReplaceProgramSettingsEdit(
                ProgramSettings(
                    FrameRate(25, 1),
                    ProgramCanvas(1_280, 720, Fraction(1, 1)),
                )
            ),
            ProgramSettingsChange,
        ),
    ],
)
def test_each_typed_intent_maps_to_one_h2_change_and_one_history_entry(
    operation: ProjectEditOperation,
    expected_change_type: type[object],
) -> None:
    owner = make_session()
    result = owner.editing.execute(
        request(owner, operation, transaction_id="transaction-1")
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert result.transaction_id == "transaction-1"
    assert result.entry_id is not None
    assert result.error is None
    observed = owner.observe()
    assert observed.project_revision == 1
    assert observed.history.cursor == len(observed.history.entries) == 1
    assert len(observed.history.entries[0].changes_in_application_order) == 1
    assert isinstance(
        observed.history.entries[0].changes_in_application_order[0],
        expected_change_type,
    )


def test_linked_closure_is_recomputed_from_current_candidate() -> None:
    owner = make_session()
    result = owner.editing.execute(
        request(
            owner,
            MoveClipEdit(
                "clip-audio",
                Time.seconds(8),
                target_track_id="track-a1",
            ),
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    entry = owner.observe().history.entries[0]
    change = entry.changes_in_application_order[0]
    assert isinstance(change, TimelineGraphChange)
    assert {item.clip.clip_id for item in change.before.clips} == {
        "clip-video",
        "clip-audio",
    }
    assert {link.link_id for link in change.before.links} == {"link-1"}
    assert clip_start(owner, "clip-video") == Time.seconds(8)
    assert clip_start(owner, "clip-audio") == Time.seconds(8)


def test_graph_and_settings_share_one_execute_commit_entry_and_replay_order() -> None:
    owner = make_session()
    before = owner.observe()
    after_settings = ProgramSettings(
        before.candidate.program_settings.edit_rate,
        ProgramCanvas(1_280, 720, Fraction(1, 1)),
    )
    result = owner.editing.execute(
        request(
            owner,
            MoveClipEdit("clip-text", Time.seconds(6)),
            ReplaceProgramSettingsEdit(after_settings),
            transaction_id="transaction-composite",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    committed = owner.observe()
    assert committed.project_revision == 1
    assert committed.history.cursor == len(committed.history.entries) == 1
    assert tuple(
        type(change)
        for change in committed.history.entries[0].changes_in_application_order
    ) == (TimelineGraphChange, ProgramSettingsChange)
    assert clip_start(owner, "clip-text") == Time.seconds(6)
    assert committed.candidate.program_settings == after_settings

    undo = owner.editing.undo(expected=owner.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    undone = owner.observe()
    assert undone.project_revision == 2
    assert undone.history.cursor == 0
    assert clip_start(owner, "clip-text") == Time.zero()
    assert undone.candidate.program_settings == before.candidate.program_settings

    redo = owner.editing.redo(expected=owner.editing.observe().version)
    assert redo.status is ProjectEditStatus.COMMITTED
    redone = owner.observe()
    assert redone.project_revision == 3
    assert redone.history.cursor == 1
    assert clip_start(owner, "clip-text") == Time.seconds(6)
    assert redone.candidate.program_settings == after_settings


def test_split_generated_ids_are_recorded_once_and_redo_replays_them() -> None:
    owner = make_session()
    committed = owner.editing.execute(
        request(owner, SplitClipEdit("clip-text", Time.seconds(2)))
    )
    assert committed.status is ProjectEditStatus.COMMITTED
    after_split = owner.observe()
    change = after_split.history.entries[0].changes_in_application_order[0]
    assert isinstance(change, TimelineGraphChange)
    right_ids = {
        placed.clip.clip_id
        for placed in change.after.clips
        if placed.clip.clip_id != "clip-text"
    }
    assert len(right_ids) == 1

    assert owner.editing.undo(
        expected=owner.editing.observe().version
    ).status is ProjectEditStatus.COMMITTED
    assert owner.editing.redo(
        expected=owner.editing.observe().version
    ).status is ProjectEditStatus.COMMITTED
    timeline = owner.observe().candidate.project.get_timeline("timeline-1")
    assert right_ids.issubset({item.id for track in timeline.tracks for item in track.items})


def test_no_op_nothing_stale_invalid_and_transaction_failure_are_atomic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_session()
    initial = owner.observe()
    no_op = owner.editing.execute(
        request(
            owner,
            MoveClipEdit("clip-text", Time.zero()),
            transaction_id="transaction-no-op",
        )
    )
    assert no_op.status is ProjectEditStatus.NO_OP
    assert no_op.transaction_id == "transaction-no-op"
    assert owner.observe().state_id == initial.state_id

    for result, code in (
        (
            owner.editing.undo(expected=owner.editing.observe().version),
            ProjectEditingErrorCode.NOTHING_TO_UNDO,
        ),
        (
            owner.editing.redo(expected=owner.editing.observe().version),
            ProjectEditingErrorCode.NOTHING_TO_REDO,
        ),
    ):
        assert result.status is ProjectEditStatus.REJECTED
        assert result.error is not None and result.error.code is code
        assert result.transaction_id is None
        assert result.observation.version == owner.editing.observe().version

    stale_version = replace(owner.editing.observe().version, project_revision=99)
    stale = owner.editing.execute(
        ProjectEditRequest(
            stale_version,
            (DeleteClipEdit("clip-text"),),
            "Stale",
            transaction_id="transaction-stale",
        )
    )
    assert stale.status is ProjectEditStatus.REJECTED
    assert stale.error is not None
    assert stale.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert stale.observation == owner.editing.observe()

    wrong_session = replace(
        owner.editing.observe().version,
        session_id="another-session",
    )
    active_session_stale = owner.editing.execute(
        ProjectEditRequest(
            wrong_session,
            (DeleteClipEdit("clip-text"),),
            "Wrong session",
            transaction_id="transaction-wrong-session",
        )
    )
    assert active_session_stale.error is not None
    assert active_session_stale.error.code is ProjectEditingErrorCode.SESSION_STALE
    assert active_session_stale.observation == owner.editing.observe()

    import movix.editing.project_edits as edits_module

    def invalid_builder(**_kwargs: object) -> object:
        raise ValueError("injected invalid composite")

    monkeypatch.setattr(
        edits_module,
        "_build_project_mutation_transaction",
        invalid_builder,
    )
    invalid = owner.editing.execute(
        request(owner, DeleteClipEdit("clip-text"), transaction_id="transaction-invalid")
    )
    assert invalid.status is ProjectEditStatus.REJECTED
    assert invalid.error is not None
    assert invalid.error.code is ProjectEditingErrorCode.INVALID_REQUEST
    monkeypatch.undo()

    before_failure = owner.observe()
    failed = owner.editing.execute(
        request(
            owner,
            MoveClipEdit("clip-text", Time.seconds(-1)),
            transaction_id="transaction-failed",
        )
    )
    assert failed.status is ProjectEditStatus.REJECTED
    assert failed.error is not None
    assert failed.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    after_failure = owner.observe()
    assert after_failure.state_id == before_failure.state_id
    assert after_failure.project_revision == before_failure.project_revision
    assert after_failure.history == before_failure.history
    assert after_failure.current_snapshot == before_failure.current_snapshot

    before_composite_failure = owner.observe()
    composite_failure = owner.editing.execute(
        request(
            owner,
            MoveClipEdit("clip-text", Time.seconds(6)),
            DeleteClipEdit("missing-clip"),
            transaction_id="transaction-partial-failure",
        )
    )
    assert composite_failure.status is ProjectEditStatus.REJECTED
    assert composite_failure.error is not None
    assert composite_failure.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    after_composite_failure = owner.observe()
    assert after_composite_failure.state_id == before_composite_failure.state_id
    assert after_composite_failure.history == before_composite_failure.history
    assert clip_start(owner, "clip-text") == Time.zero()


@pytest.mark.parametrize("internal_code", tuple(InternalErrorCode))
def test_all_internal_rejection_codes_map_to_typed_public_result(
    internal_code: InternalErrorCode,
) -> None:
    observation = make_session().editing.observe()
    internal = InternalEditResult(
        InternalEditStatus.REJECTED,
        transaction_id="transaction-1",
        error=InternalEditingError.from_details(
            internal_code,
            "rejected",
            {"core_code": "invalid_time", "path": "timeline"},
        ),
    )
    public = _public_result(internal, observation)
    expected = (
        ProjectEditingErrorCode.INVALID_REQUEST
        if internal_code is InternalErrorCode.INVALID_TRANSACTION
        else ProjectEditingErrorCode(internal_code.value)
    )
    assert public.status is ProjectEditStatus.REJECTED
    assert public.observation is observation
    assert public.error is not None and public.error.code is expected
    assert public.error.cause_code == "invalid_time"
    assert public.error.cause_path == "timeline"


class _RejectingPort(_ObservationPort):
    def __init__(
        self,
        observation: ProjectEditObservation,
        code: ProjectEditingErrorCode,
    ) -> None:
        super().__init__([observation])
        self.code = code

    def _result(self, transaction_id: str | None) -> ProjectEditResult:
        observation = self.observe_editing()
        return ProjectEditResult(
            ProjectEditStatus.REJECTED,
            observation,
            transaction_id=transaction_id,
            error=ProjectEditingError(self.code, "blocked"),
        )

    def execute_editing(self, request: ProjectEditRequest) -> ProjectEditResult:
        return self._result(request.transaction_id)

    def undo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        return self._result(None)

    def redo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        return self._result(None)


def test_not_editable_uses_current_owner_observation_and_terminal_stale_uses_old_owner() -> None:
    current = make_session().editing.observe()
    not_editable = _bind_project_edit_session(
        _RejectingPort(current, ProjectEditingErrorCode.SESSION_NOT_EDITABLE)
    )
    blocked = not_editable.execute(
        ProjectEditRequest(
            current.version,
            (DeleteClipEdit("clip-text"),),
            "Blocked",
            transaction_id="transaction-blocked",
        )
    )
    assert blocked.error is not None
    assert blocked.error.code is ProjectEditingErrorCode.SESSION_NOT_EDITABLE
    assert blocked.observation is current

    old_terminal = current
    successor = replace(
        current,
        version=ProjectEditVersion(
            "session-2",
            "project-2",
            "sequence-2",
            "timeline-2",
            0,
        ),
        history=ProjectHistoryObservation(
            "session-2",
            "project-2",
            "sequence-2",
            0,
            0,
            False,
            False,
            None,
            None,
        ),
    )
    stale = _bind_project_edit_session(
        _RejectingPort(old_terminal, ProjectEditingErrorCode.SESSION_STALE)
    )
    assert stale.observe() is old_terminal
    rejected = stale.undo(expected=successor.version)
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.SESSION_STALE
    assert rejected.observation is old_terminal
    assert rejected.observation is not successor


def test_native_modules_do_not_import_or_wrap_legacy_editing_stack() -> None:
    root = Path(__file__).parents[2]
    modules = (
        root / "src/movix/editing/project_session.py",
        root / "src/movix/editing/project_edits.py",
        root / "src/movix/editing/project_result.py",
        root / "src/movix/editing/project_history.py",
    )
    forbidden_names = {
        "TimelineEditSession",
        "EditHistory",
        "EditCommand",
        "HistoryEntry",
    }
    for path in modules:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported_modules = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        assert not any(
            module.endswith((".session", ".history", ".commands"))
            for module in imported_modules
        )
        assert forbidden_names.isdisjoint(names)


def test_npe_names_remain_owner_module_only_and_all_package_roots_are_unchanged() -> None:
    assert NPE_NAMES.isdisjoint(editing_public_names)
    editing_package = importlib.import_module("movix.editing")
    assert all(not hasattr(editing_package, name) for name in NPE_NAMES)
    expected_counts = {
        "movix.core": 40,
        "movix.compiler": 2,
        "movix.editing": 21,
        "movix.media": 24,
        "movix.export": 91,
        "movix.app": 105,
        "movix.ui": 11,
        "movix.ui.viewmodel": 6,
        "movix.ui.qt": 20,
    }
    for package_name, expected_count in expected_counts.items():
        package = importlib.import_module(package_name)
        names = tuple(package.__all__)
        assert len(names) == expected_count
        assert len(names) == len(set(names))
        assert all(getattr(package, name) is not None for name in names)
