from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import fields, replace
from pathlib import Path

import pytest

from movix.app import (
    DocumentSession,
    DocumentSessionError,
    DocumentSessionErrorCode,
    DocumentSourceKind,
    DocumentState,
    DocumentStatus,
    FakeProjectStorage,
    NewProjectRequest,
    OpenProjectRequest,
    ProjectLoadRequest,
    ProjectPublicationReceipt,
    ProjectPublishRequest,
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    StandardLibraryProjectStorage,
    TimelineEditCoordinator,
    create_project_snapshot,
)
from movix.core import (
    PROJECT_JSON_SCHEMA,
    FrameRate,
    Project,
    Time,
    TrackKind,
)
from movix.editing import EditingError
from movix.ui import MoveClipIntent

from tests.core.support import make_linked_av_scenario


class _IdentityFactory:
    def __init__(self, *values: str) -> None:
        self._values = iter(values)
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        return next(self._values)


class _ObservingStorage(FakeProjectStorage):
    def __init__(self, files: dict[Path, bytes] | None = None) -> None:
        super().__init__(files)
        self.session: DocumentSession | None = None
        self.observed_states: list[DocumentState] = []
        self.observed_projects: list[Project | None] = []
        self.published_requests: list[ProjectPublishRequest] = []

    def load_candidate(self, request: ProjectLoadRequest):
        assert self.session is not None
        self.observed_states.append(self.session.state)
        self.observed_projects.append(self.session.current_project)
        return super().load_candidate(request)

    def publish(self, request: ProjectPublishRequest):
        assert self.session is not None
        self.observed_states.append(self.session.state)
        self.observed_projects.append(self.session.current_project)
        self.published_requests.append(request)
        return super().publish(request)


class _StaleCandidateStorage(FakeProjectStorage):
    def load_candidate(self, request: ProjectLoadRequest):
        candidate = super().load_candidate(request)
        return replace(candidate, operation_id="stale-load-operation")


class _ReentrantStorage(FakeProjectStorage):
    def __init__(self, files: dict[Path, bytes]) -> None:
        super().__init__(files)
        self.session: DocumentSession | None = None
        self.reentrant_error: DocumentSessionError | None = None

    def load_candidate(self, request: ProjectLoadRequest):
        assert self.session is not None
        try:
            self.session.open_project(OpenProjectRequest(request.path))
        except DocumentSessionError as error:
            self.reentrant_error = error
        return super().load_candidate(request)


class _WrongReceiptTargetStorage(FakeProjectStorage):
    def __init__(self, wrong_target: Path) -> None:
        super().__init__()
        self._wrong_target = wrong_target

    def publish(self, request: ProjectPublishRequest):
        receipt = super().publish(request)
        return replace(receipt, target=self._wrong_target)


class _PostPublishResolveGuardStorage(FakeProjectStorage):
    def __init__(self, files: dict[Path, bytes] | None = None) -> None:
        super().__init__(files)
        self.publish_returned = False

    def publish(self, request: ProjectPublishRequest):
        receipt = super().publish(request)
        self.publish_returned = True
        return receipt


class _ReentrantSaveStorage(FakeProjectStorage):
    def __init__(self, files: dict[Path, bytes]) -> None:
        super().__init__(files)
        self.session: DocumentSession | None = None
        self.on_publish: Callable[[ProjectPublishRequest], None] | None = None

    def publish(self, request: ProjectPublishRequest):
        if self.on_publish is not None:
            self.on_publish(request)
        return super().publish(request)


class _ReceiptMutatingStorage(FakeProjectStorage):
    def __init__(
        self,
        files: dict[Path, bytes],
        mutate: Callable[
            [ProjectPublicationReceipt], ProjectPublicationReceipt
        ],
    ) -> None:
        super().__init__(files)
        self._mutate = mutate

    def publish(self, request: ProjectPublishRequest):
        return self._mutate(super().publish(request))


class _StaleSessionReceiptStorage(FakeProjectStorage):
    def __init__(self, files: dict[Path, bytes]) -> None:
        super().__init__(files)
        self.session: DocumentSession | None = None

    def publish(self, request: ProjectPublishRequest):
        receipt = super().publish(request)
        assert self.session is not None
        self.session._session_id = "replacement-session"  # type: ignore[attr-defined]
        return receipt


def test_initial_state_is_no_document_and_contains_no_active_payload() -> None:
    session = DocumentSession(storage=FakeProjectStorage())

    assert session.state == DocumentState(
        status=DocumentStatus.NO_DOCUMENT,
        state_revision=0,
        session_id=None,
        operation_id=None,
        project_id=None,
        timeline_id=None,
        display_name=None,
        path=None,
        source_kind=None,
        observed_schema=None,
        project_revision=0,
        is_dirty=False,
        last_error=None,
    )
    assert session.current_project is None
    assert session.timeline_edit_session is None


def test_new_activates_only_after_publication_with_30_fps_v1_a1_and_empty_history(
    tmp_path: Path,
) -> None:
    target = tmp_path / "new-project.movix"
    storage = _ObservingStorage()
    session = DocumentSession(
        storage=storage,
        operation_id_factory=_IdentityFactory("new-operation-1"),
        session_id_factory=_IdentityFactory("new-session-1"),
    )
    storage.session = session

    state = session.new_project(
        NewProjectRequest(target, "New Project", replace_existing=False)
    )

    assert storage.observed_states[0].status is DocumentStatus.OPENING
    assert storage.observed_states[0].operation_id == "new-operation-1"
    assert storage.observed_projects == [None]
    assert state.status is DocumentStatus.READY
    assert state.session_id == "new-session-1"
    assert state.operation_id is None
    assert state.path == target
    assert state.source_kind is DocumentSourceKind.CANONICAL
    assert state.observed_schema == PROJECT_JSON_SCHEMA
    assert not state.is_dirty
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    timeline = project.get_timeline(state.timeline_id)
    assert timeline.edit_rate == FrameRate(30, 1)
    assert [(track.name, track.kind, track.items) for track in timeline.tracks] == [
        ("V1", TrackKind.VIDEO, ()),
        ("A1", TrackKind.AUDIO, ()),
    ]
    assert editing.history.entries == ()
    assert editing.history.cursor == editing.history.saved_cursor == 0
    assert storage.effects[0][0] == "new-operation-1"


@pytest.mark.parametrize(
    ("phase", "code"),
    [
        (ProjectStoragePhase.WRITE, ProjectStorageErrorCode.WRITE_FAILED),
        (ProjectStoragePhase.VERIFY, ProjectStorageErrorCode.VERIFY_FAILED),
        (ProjectStoragePhase.PUBLISH, ProjectStorageErrorCode.REPLACE_FAILED),
        (ProjectStoragePhase.WRITE, ProjectStorageErrorCode.PERMISSION_DENIED),
        (ProjectStoragePhase.FLUSH, ProjectStorageErrorCode.DISK_FULL),
        (
            ProjectStoragePhase.PUBLISH,
            ProjectStorageErrorCode.SHARING_VIOLATION,
        ),
        (
            ProjectStoragePhase.PUBLISH,
            ProjectStorageErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
        ),
    ],
)
def test_new_failure_preserves_old_active_truth_history_and_target_bytes(
    tmp_path: Path,
    phase: ProjectStoragePhase,
    code: ProjectStorageErrorCode,
) -> None:
    old_path = tmp_path / "old.movix"
    target = tmp_path / "replacement.movix"
    old_target_bytes = b"existing-target-byte-for-byte"
    project = make_linked_av_scenario().project
    storage = FakeProjectStorage(
        {
            old_path: _project_bytes(project),
            target: old_target_bytes,
        }
    )
    storage.fail_next(phase, code=code)
    session = DocumentSession(
        storage=storage,
        operation_id_factory=_IdentityFactory("open-old", "new-failing"),
        session_id_factory=_IdentityFactory("old-session", "new-candidate"),
    )
    session.open_project(OpenProjectRequest(old_path))
    current = session.current_project
    editing = session.timeline_edit_session
    before = session.state
    assert current is not None and editing is not None

    with pytest.raises(ProjectStorageError) as raised:
        session.new_project(
            NewProjectRequest(target, "Replacement", replace_existing=True)
        )

    assert raised.value.code is code
    after = session.state
    assert _active_truth(after) == _active_truth(before)
    assert session.current_project is current
    assert session.timeline_edit_session is editing
    assert editing.history.entries == ()
    assert after.last_error is not None
    assert after.last_error.code == code.value
    assert storage.read_file(target) == old_target_bytes


def test_new_failure_without_old_document_does_not_activate(
    tmp_path: Path,
) -> None:
    target = tmp_path / "new.movix"
    storage = FakeProjectStorage()
    storage.fail_next(ProjectStoragePhase.WRITE)
    session = DocumentSession(storage=storage)

    with pytest.raises(ProjectStorageError):
        session.new_project(
            NewProjectRequest(target, "Never Active", replace_existing=False)
        )

    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.state.session_id is None
    assert session.current_project is None


def test_new_no_clobber_requires_explicit_replace_intent(tmp_path: Path) -> None:
    target = tmp_path / "exists.movix"
    old_bytes = b"do-not-overwrite"
    storage = FakeProjectStorage({target: old_bytes})
    session = DocumentSession(storage=storage)

    with pytest.raises(ProjectStorageError) as raised:
        session.new_project(
            NewProjectRequest(target, "No Clobber", replace_existing=False)
        )

    assert raised.value.code is ProjectStorageErrorCode.TARGET_EXISTS
    assert storage.read_file(target) == old_bytes
    assert session.state.status is DocumentStatus.NO_DOCUMENT


def test_dirty_active_new_without_discard_is_rejected_before_operation_or_io(
    tmp_path: Path,
) -> None:
    old_path = tmp_path / "old.movix"
    target = tmp_path / "new.movix"
    storage = FakeProjectStorage(
        {old_path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory("open-old", "must-not-be-consumed")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
        session_id_factory=_IdentityFactory("old-session"),
    )
    session.open_project(OpenProjectRequest(old_path))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    effects = storage.effects
    history = editing.history.entries

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Blocked New", replace_existing=False)
        )

    assert (
        raised.value.code
        is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    )
    assert raised.value.operation_id is None
    assert session.state == before
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert editing.history.entries == history
    assert storage.effects == effects
    assert operation_ids.calls == 1
    assert target not in storage.paths


def test_dirty_active_open_without_discard_preserves_existing_error_and_revision(
    tmp_path: Path,
) -> None:
    old_path = tmp_path / "old.movix"
    bad_path = tmp_path / "bad.movix"
    next_path = tmp_path / "next.movix"
    storage = FakeProjectStorage(
        {
            old_path: _project_bytes(make_linked_av_scenario().project),
            bad_path: b"bad-json",
            next_path: _project_bytes(_project_with_identity("next-project")),
        }
    )
    operation_ids = _IdentityFactory(
        "open-old",
        "open-bad",
        "must-not-be-consumed",
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
        session_id_factory=_IdentityFactory("old-session"),
    )
    session.open_project(OpenProjectRequest(old_path))
    with pytest.raises(ProjectStorageError):
        session.open_project(OpenProjectRequest(bad_path))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    effects = storage.effects
    assert before.is_dirty and before.last_error is not None

    with pytest.raises(DocumentSessionError) as raised:
        session.open_project(OpenProjectRequest(next_path))

    assert (
        raised.value.code
        is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    )
    assert session.state == before
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert storage.effects == effects
    assert operation_ids.calls == 2


def test_dirty_discard_authorization_does_not_destroy_old_session_on_open_failure(
    tmp_path: Path,
) -> None:
    old_path = tmp_path / "old.movix"
    bad_path = tmp_path / "bad.movix"
    storage = FakeProjectStorage(
        {
            old_path: _project_bytes(make_linked_av_scenario().project),
            bad_path: b"bad-json",
        }
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    before_document = project.to_dict()
    before_history = editing.history.entries

    with pytest.raises(ProjectStorageError):
        session.open_project(
            OpenProjectRequest(bad_path, discard_dirty=True)
        )

    after = session.state
    assert _active_truth(after) == _active_truth(before)
    assert after.is_dirty
    assert session.current_project is project
    assert project.to_dict() == before_document
    assert session.timeline_edit_session is editing
    assert editing.history.entries == before_history


def test_dirty_discard_authorization_switches_only_after_open_success(
    tmp_path: Path,
) -> None:
    old_path = tmp_path / "old.movix"
    next_path = tmp_path / "next.movix"
    storage = FakeProjectStorage(
        {
            old_path: _project_bytes(make_linked_av_scenario().project),
            next_path: _project_bytes(_project_with_identity("next-project")),
        }
    )
    session = DocumentSession(
        storage=storage,
        session_id_factory=_IdentityFactory("old-session", "next-session"),
    )
    session.open_project(OpenProjectRequest(old_path))
    old_editing = session.timeline_edit_session
    assert old_editing is not None
    assert old_editing.move(
        "clip-video-left", new_start=Time.seconds(1)
    ).accepted
    assert session.state.is_dirty

    state = session.open_project(
        OpenProjectRequest(next_path, discard_dirty=True)
    )

    assert state.session_id == "next-session"
    assert state.project_id == "next-project"
    assert state.path == next_path
    assert not state.is_dirty
    assert session.timeline_edit_session is not old_editing
    assert session.timeline_edit_session is not None
    assert session.timeline_edit_session.history.entries == ()


def test_new_rejects_receipt_with_matching_identity_hash_but_wrong_target(
    tmp_path: Path,
) -> None:
    target = tmp_path / "requested.movix"
    wrong_target = tmp_path / "different.movix"
    storage = _WrongReceiptTargetStorage(wrong_target)
    session = DocumentSession(storage=storage)

    with pytest.raises(ProjectStorageError) as raised:
        session.new_project(
            NewProjectRequest(target, "Wrong receipt", replace_existing=False)
        )

    assert raised.value.code is ProjectStorageErrorCode.VERIFY_FAILED
    assert raised.value.phase is ProjectStoragePhase.PUBLISH
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.state.path is None
    assert session.state.session_id is None
    assert session.state.last_error is not None
    assert session.state.last_error.code == "document_verify_failed"


def test_new_accepts_standard_storage_parent_normalized_receipt_target(
    tmp_path: Path,
) -> None:
    requested = tmp_path / "not-created" / ".." / "normalized.movix"
    expected = tmp_path / "normalized.movix"
    session = DocumentSession(storage=StandardLibraryProjectStorage())

    state = session.new_project(
        NewProjectRequest(requested, "Normalized", replace_existing=False)
    )

    assert state.status is DocumentStatus.READY
    assert state.path == expected
    assert expected.is_file()
    assert not state.is_dirty


def test_new_target_normalization_failure_precedes_storage_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old_path = tmp_path / "old.movix"
    target = tmp_path / "replacement.movix"
    old_target_bytes = b"existing-target-must-not-change"
    storage = FakeProjectStorage(
        {
            old_path: _project_bytes(make_linked_av_scenario().project),
            target: old_target_bytes,
        }
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    before = session.state
    effects = storage.effects

    def fail_resolve(_path: Path, strict: bool = False) -> Path:
        del strict
        raise PermissionError("injected target normalization failure")

    monkeypatch.setattr(Path, "resolve", fail_resolve)

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Replacement", replace_existing=True)
        )

    assert raised.value.code is DocumentSessionErrorCode.PERMISSION_DENIED
    assert raised.value.phase == "prepare"
    assert storage.effects == effects
    assert storage.read_file(target) == old_target_bytes
    assert _active_truth(session.state) == _active_truth(before)
    assert session.current_project is old_project
    assert session.timeline_edit_session is old_editing
    assert session.state.last_error is not None
    assert (
        session.state.last_error.code
        == DocumentSessionErrorCode.PERMISSION_DENIED.value
    )


def test_new_invalid_session_identity_precedes_storage_publication(
    tmp_path: Path,
) -> None:
    target = tmp_path / "invalid-session.movix"
    storage = FakeProjectStorage()
    session = DocumentSession(
        storage=storage,
        session_id_factory=_IdentityFactory(""),
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Invalid identity", replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert raised.value.phase == "prepare_activation"
    assert storage.effects == ()
    assert target not in storage.paths
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.state.session_id is None


def test_new_duplicate_session_identity_precedes_storage_publication(
    tmp_path: Path,
) -> None:
    old_path = tmp_path / "old.movix"
    target = tmp_path / "duplicate-session.movix"
    storage = FakeProjectStorage(
        {old_path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(
        storage=storage,
        session_id_factory=_IdentityFactory("same-session", "same-session"),
    )
    session.open_project(OpenProjectRequest(old_path))
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    before = session.state
    effects = storage.effects

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Duplicate identity", replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert raised.value.phase == "prepare_activation"
    assert storage.effects == effects
    assert target not in storage.paths
    assert _active_truth(session.state) == _active_truth(before)
    assert session.current_project is old_project
    assert session.timeline_edit_session is old_editing


def test_new_prepares_editing_session_before_storage_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "editing-construction.movix"
    storage = FakeProjectStorage()
    session = DocumentSession(storage=storage)

    def fail_editing_session(**_kwargs: object) -> None:
        raise RuntimeError("injected editing session construction failure")

    monkeypatch.setattr(
        "movix.app.document_session.TimelineEditSession",
        fail_editing_session,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "No publication", replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert raised.value.phase == "prepare_activation"
    assert storage.effects == ()
    assert target not in storage.paths
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.timeline_edit_session is None


def test_new_does_not_resolve_paths_after_publish_returns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "post-publish.movix"
    storage = _PostPublishResolveGuardStorage()
    session = DocumentSession(storage=storage)
    original_resolve = Path.resolve

    def guard_resolve(path: Path, strict: bool = False) -> Path:
        if storage.publish_returned:
            raise AssertionError("Path.resolve called after publication")
        return original_resolve(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", guard_resolve)

    state = session.new_project(
        NewProjectRequest(target, "Prepared activation", replace_existing=False)
    )

    assert storage.publish_returned
    assert state.status is DocumentStatus.READY
    assert state.path == target
    assert state.session_id is not None
    assert not state.is_dirty
    assert storage.read_file(target)


def test_open_canonical_is_clean_and_does_not_access_offline_media(
    tmp_path: Path,
) -> None:
    path = tmp_path / "offline.movix"
    project = make_linked_av_scenario().project
    storage = _ObservingStorage({path: _project_bytes(project)})
    session = DocumentSession(
        storage=storage,
        operation_id_factory=_IdentityFactory("open-canonical"),
        session_id_factory=_IdentityFactory("canonical-session"),
    )
    storage.session = session

    state = session.open_project(OpenProjectRequest(path))

    assert storage.observed_states[0].status is DocumentStatus.OPENING
    assert storage.observed_states[0].operation_id == "open-canonical"
    assert storage.observed_projects == [None]
    assert state.status is DocumentStatus.READY
    assert state.source_kind is DocumentSourceKind.CANONICAL
    assert state.observed_schema == PROJECT_JSON_SCHEMA
    assert state.session_id == "canonical-session"
    assert not state.is_dirty
    assert session.current_project is not None
    assert session.current_project.assets[0].uri == "media/camera-av.mp4"
    assert session.timeline_edit_session is not None
    assert session.timeline_edit_session.history.entries == ()


def test_open_v01_is_migrated_in_memory_but_classified_legacy_and_clean(
    tmp_path: Path,
) -> None:
    path = tmp_path / "legacy.movix"
    legacy_path = (
        Path(__file__).parents[1]
        / "vectors"
        / "core_v0_2"
        / "v0_1"
        / "project_migration_and_link.json"
    )
    vector = json.loads(legacy_path.read_text(encoding="utf-8"))
    storage = FakeProjectStorage(
        {
            path: json.dumps(
                vector["cases"][0]["input_project"],
                ensure_ascii=False,
            ).encode("utf-8")
        }
    )
    session = DocumentSession(storage=storage)

    state = session.open_project(OpenProjectRequest(path))

    assert state.observed_schema == "movix.project.v0.1"
    assert state.source_kind is DocumentSourceKind.LEGACY
    assert not state.is_dirty
    assert session.current_project is not None
    assert session.current_project.to_dict()["schema"] == PROJECT_JSON_SCHEMA


def test_open_v02_movix_json_is_legacy_even_with_canonical_schema(
    tmp_path: Path,
) -> None:
    path = tmp_path / "project.movix.json"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)

    state = session.open_project(OpenProjectRequest(path))

    assert state.observed_schema == PROJECT_JSON_SCHEMA
    assert state.source_kind is DocumentSourceKind.LEGACY
    assert not state.is_dirty


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        (b"not-json", ProjectStorageErrorCode.INVALID_JSON.value),
        (
            json.dumps({"schema": "movix.project.v999"}).encode("utf-8"),
            ProjectStorageErrorCode.SCHEMA_UNSUPPORTED.value,
        ),
        (
            json.dumps(
                {
                    **make_linked_av_scenario().project.to_dict(),
                    "name": 7,
                }
            ).encode("utf-8"),
            ProjectStorageErrorCode.PROJECT_INVALID.value,
        ),
    ],
)
def test_open_storage_validation_failures_are_atomic_and_structured(
    tmp_path: Path,
    payload: bytes,
    expected_code: str,
) -> None:
    old_path = tmp_path / "old.movix"
    bad_path = tmp_path / "bad.movix"
    old_project = make_linked_av_scenario().project
    storage = FakeProjectStorage(
        {
            old_path: _project_bytes(old_project),
            bad_path: payload,
        }
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    before = session.state
    current = session.current_project
    editing = session.timeline_edit_session

    with pytest.raises(ProjectStorageError):
        session.open_project(OpenProjectRequest(bad_path))

    after = session.state
    assert _active_truth(after) == _active_truth(before)
    assert session.current_project is current
    assert session.timeline_edit_session is editing
    assert after.last_error is not None
    assert after.last_error.code == expected_code


def test_open_missing_main_timeline_is_atomic_lifecycle_error(
    tmp_path: Path,
) -> None:
    path = tmp_path / "missing-main.movix"
    project = Project.create(name="Missing main")
    project.create_timeline(name="Unused", edit_rate=FrameRate(24, 1))
    storage = FakeProjectStorage({path: _project_bytes(project)})
    session = DocumentSession(storage=storage)

    with pytest.raises(DocumentSessionError) as raised:
        session.open_project(OpenProjectRequest(path))

    assert raised.value.code is DocumentSessionErrorCode.MAIN_TIMELINE_MISSING
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.state.last_error is not None
    assert session.state.last_error.code == "document_main_timeline_missing"


def test_successful_document_switches_create_new_session_id(tmp_path: Path) -> None:
    first = tmp_path / "first.movix"
    second = tmp_path / "second.movix"
    storage = FakeProjectStorage(
        {
            first: _project_bytes(make_linked_av_scenario().project),
            second: _project_bytes(make_linked_av_scenario().project),
        }
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=_IdentityFactory("open-1", "open-2"),
        session_id_factory=_IdentityFactory("session-1", "session-2"),
    )

    first_state = session.open_project(OpenProjectRequest(first))
    second_state = session.open_project(OpenProjectRequest(second))

    assert first_state.session_id == "session-1"
    assert second_state.session_id == "session-2"
    assert first_state.session_id != second_state.session_id
    assert [effect[0] for effect in storage.effects] == ["open-1", "open-2"]


def test_stale_candidate_cannot_activate_or_replace_the_previous_error(
    tmp_path: Path,
) -> None:
    bad_path = tmp_path / "bad.movix"
    valid_path = tmp_path / "valid.movix"
    storage = _StaleCandidateStorage(
        {
            bad_path: b"bad-json",
            valid_path: _project_bytes(make_linked_av_scenario().project),
        }
    )
    session = DocumentSession(storage=storage)
    with pytest.raises(ProjectStorageError):
        session.open_project(OpenProjectRequest(bad_path))
    previous_error = session.state.last_error

    with pytest.raises(DocumentSessionError) as raised:
        session.open_project(OpenProjectRequest(valid_path))

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.state.last_error == previous_error
    assert session.current_project is None
    assert session.state.session_id is None


def test_reentrant_document_operation_is_rejected_before_second_io(
    tmp_path: Path,
) -> None:
    path = tmp_path / "project.movix"
    storage = _ReentrantStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    storage.session = session

    state = session.open_project(OpenProjectRequest(path))

    assert state.status is DocumentStatus.READY
    assert storage.reentrant_error is not None
    assert (
        storage.reentrant_error.code
        is DocumentSessionErrorCode.OPERATION_ACTIVE
    )
    assert [phase for _, phase in storage.effects] == [ProjectStoragePhase.LOAD]


def test_save_without_active_document_is_structured_and_has_no_io() -> None:
    storage = FakeProjectStorage()
    session = DocumentSession(storage=storage)
    before = session.state

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    assert raised.value.code is DocumentSessionErrorCode.NO_ACTIVE_PROJECT
    assert session.state == before
    assert storage.effects == ()


def test_clean_canonical_save_is_a_complete_state_and_io_noop(
    tmp_path: Path,
) -> None:
    path = tmp_path / "clean.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory("open-clean", "must-not-be-consumed")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    before = session.state
    effects = storage.effects

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    assert raised.value.code is DocumentSessionErrorCode.CLEAN
    assert session.state == before
    assert storage.effects == effects
    assert operation_ids.calls == 1


def test_clean_legacy_save_is_a_complete_state_and_io_noop(
    tmp_path: Path,
) -> None:
    path = tmp_path / "legacy.movix.json"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes})
    operation_ids = _IdentityFactory("open-legacy", "must-not-be-consumed")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    before = session.state
    effects = storage.effects
    history = (
        editing.history.entries,
        editing.history.cursor,
        editing.history.saved_cursor,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    assert raised.value.code is DocumentSessionErrorCode.CLEAN
    assert session.state == before
    assert storage.effects == effects
    assert operation_ids.calls == 1
    assert (
        editing.history.entries,
        editing.history.cursor,
        editing.history.saved_cursor,
    ) == history
    assert storage.read_file(path) == source_bytes


def test_dirty_legacy_save_requires_save_as_without_touching_source(
    tmp_path: Path,
) -> None:
    path = tmp_path / "dirty-legacy.movix.json"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes})
    operation_ids = _IdentityFactory(
        "open-dirty-legacy",
        "must-not-be-consumed",
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    before_project = project.to_dict()
    effects = storage.effects
    history = (
        editing.history.entries,
        editing.history.cursor,
        editing.history.saved_cursor,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    assert raised.value.code is DocumentSessionErrorCode.SAVE_AS_REQUIRED
    assert session.state == before
    assert project.to_dict() == before_project
    assert storage.effects == effects
    assert operation_ids.calls == 1
    assert (
        editing.history.entries,
        editing.history.cursor,
        editing.history.saved_cursor,
    ) == history
    assert storage.read_file(path) == source_bytes


def test_legacy_save_observes_uncached_project_change_before_routing_save_as(
    tmp_path: Path,
) -> None:
    path = tmp_path / "uncached-legacy.movix.json"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes})
    operation_ids = _IdentityFactory(
        "open-uncached-legacy",
        "must-not-be-consumed",
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    clean = session.state
    effects = storage.effects
    session.guard_persistent_mutation()
    project.create_timeline(name="Uncached", edit_rate=FrameRate(30, 1))

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    observed = session.state
    assert raised.value.code is DocumentSessionErrorCode.SAVE_AS_REQUIRED
    assert observed.is_dirty
    assert observed.state_revision == clean.state_revision + 1
    assert observed.project_revision == clean.project_revision + 1
    assert observed.session_id == clean.session_id
    assert observed.path == clean.path
    assert observed.source_kind is DocumentSourceKind.LEGACY
    assert editing.history.entries == ()
    assert editing.history.cursor == editing.history.saved_cursor == 0
    assert storage.effects == effects
    assert operation_ids.calls == 1
    assert storage.read_file(path) == source_bytes


def test_dirty_canonical_save_freezes_request_and_commits_baseline_and_history(
    tmp_path: Path,
) -> None:
    path = tmp_path / "save.movix"
    original_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = _ObservingStorage({path: original_bytes})
    session = DocumentSession(
        storage=storage,
        operation_id_factory=_IdentityFactory("open-save", "save-operation"),
        session_id_factory=_IdentityFactory("stable-session"),
    )
    storage.session = session
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    frozen = create_project_snapshot(session.current_project)

    saved = session.save_project()

    request = storage.published_requests[0]
    saving = storage.observed_states[-1]
    assert saving.status is DocumentStatus.SAVING
    assert saving.operation_id == "save-operation"
    assert saving.session_id == before.session_id == saved.session_id
    assert request.operation_id == "save-operation"
    assert request.target == path
    assert request.replace_existing is True
    assert request.snapshot.matches(frozen)
    assert saved.status is DocumentStatus.READY
    assert saved.operation_id is None
    assert saved.path == before.path
    assert saved.source_kind is before.source_kind
    assert saved.observed_schema == before.observed_schema
    assert saved.project_revision == before.project_revision
    assert saved.state_revision == before.state_revision + 2
    assert not saved.is_dirty
    assert saved.last_error is None
    assert editing.history.saved_cursor == editing.history.cursor == 1
    assert session._active is not None  # type: ignore[attr-defined]
    assert (  # type: ignore[attr-defined]
        session._active.saved_baseline is request.snapshot
    )
    assert storage.read_file(path) != original_bytes

    assert editing.move("clip-video-left", new_start=Time.seconds(2)).accepted
    assert session.state.is_dirty
    assert session.state.project_revision == saved.project_revision + 1


def test_save_observes_uncached_project_change_before_publication(
    tmp_path: Path,
) -> None:
    path = tmp_path / "uncached.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    assert project is not None
    clean = session.state
    project.create_timeline(name="Uncached", edit_rate=FrameRate(30, 1))

    saved = session.save_project()

    assert not saved.is_dirty
    assert saved.project_revision == clean.project_revision + 1


def test_standard_storage_canonical_save_replaces_active_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "standard-save.movix"
    path.write_bytes(_project_bytes(make_linked_av_scenario().project))
    session = DocumentSession(storage=StandardLibraryProjectStorage())
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted

    saved = session.save_project()
    restored = Project.load_json(path)

    assert not saved.is_dirty
    assert saved.path == path
    assert restored.get_timeline("timeline-1").get_item(
        "clip-video-left"
    ).timeline_range.start == Time.seconds(1)


def test_saving_rejects_all_persistent_mutations_and_document_reentry(
    tmp_path: Path,
) -> None:
    path = tmp_path / "saving.movix"
    new_target = tmp_path / "blocked-new.movix"
    storage = _ReentrantSaveStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory(
        "open-saving",
        "save-saving",
        "must-not-be-consumed",
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    storage.session = session
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    assert editing.move("clip-video-left", new_start=Time.seconds(2)).accepted
    assert editing.undo().accepted
    assert editing.can_undo and editing.can_redo and session.state.is_dirty
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id=session.state.timeline_id,
        editing_session=editing,
    )

    def verify_reentrant_gates(_request: ProjectPublishRequest) -> None:
        before_project = project.to_dict()
        before_entries = editing.history.entries
        before_cursor = editing.history.cursor
        before_saved_cursor = editing.history.saved_cursor
        before_state = session.state
        before_effects = storage.effects
        edit_results = (
            editing.move("clip-video-left", new_start=Time.seconds(3)),
            editing.trim_start("clip-video-left", new_start=Time.seconds(1)),
            editing.trim_end("clip-video-left", new_end=Time.seconds(8)),
            editing.delete("clip-video-left"),
            editing.split("clip-video-left", at=Time.seconds(4)),
            editing.undo(),
            editing.redo(),
        )
        for result in edit_results:
            assert not result.accepted
            assert isinstance(result.error, EditingError)
            assert result.error.code == DocumentSessionErrorCode.SAVING.value
            assert project.to_dict() == before_project
            assert editing.history.entries == before_entries
            assert editing.history.cursor == before_cursor
            assert editing.history.saved_cursor == before_saved_cursor
            assert session.state == before_state
        coordinated = coordinator.apply_move_intent(
            MoveClipIntent("clip-video-left", Time.seconds(3))
        )
        assert not coordinated.accepted
        assert isinstance(coordinated.error, EditingError)
        assert coordinated.error.code == DocumentSessionErrorCode.SAVING.value
        for operation in (
            lambda: session.new_project(
                NewProjectRequest(
                    new_target,
                    "Blocked",
                    replace_existing=False,
                    discard_dirty=True,
                )
            ),
            lambda: session.open_project(
                OpenProjectRequest(path, discard_dirty=True)
            ),
            session.save_project,
            session.guard_persistent_mutation,
            session.refresh_project_state,
        ):
            with pytest.raises(DocumentSessionError) as raised:
                operation()
            assert raised.value.code is DocumentSessionErrorCode.SAVING
            assert session.state == before_state
        assert project.to_dict() == before_project
        assert editing.history.entries == before_entries
        assert editing.history.cursor == before_cursor
        assert editing.history.saved_cursor == before_saved_cursor
        assert storage.effects == before_effects

    storage.on_publish = verify_reentrant_gates

    saved = session.save_project()

    assert saved.status is DocumentStatus.READY
    assert not saved.is_dirty
    assert operation_ids.calls == 2
    assert {operation_id for operation_id, _ in storage.effects} == {
        "open-saving",
        "save-saving",
    }


@pytest.mark.parametrize(
    ("phase", "code"),
    [
        (ProjectStoragePhase.WRITE, ProjectStorageErrorCode.WRITE_FAILED),
        (ProjectStoragePhase.FLUSH, ProjectStorageErrorCode.WRITE_FAILED),
        (ProjectStoragePhase.VERIFY, ProjectStorageErrorCode.VERIFY_FAILED),
        (ProjectStoragePhase.WRITE, ProjectStorageErrorCode.PERMISSION_DENIED),
        (ProjectStoragePhase.FLUSH, ProjectStorageErrorCode.DISK_FULL),
        (
            ProjectStoragePhase.PUBLISH,
            ProjectStorageErrorCode.SHARING_VIOLATION,
        ),
        (ProjectStoragePhase.PUBLISH, ProjectStorageErrorCode.REPLACE_FAILED),
        (
            ProjectStoragePhase.PUBLISH,
            ProjectStorageErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
        ),
    ],
)
def test_save_storage_failures_preserve_file_dirty_project_and_history(
    tmp_path: Path,
    phase: ProjectStoragePhase,
    code: ProjectStorageErrorCode,
) -> None:
    path = tmp_path / "failure.movix"
    old_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: old_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    before_project = project.to_dict()
    before_entries = editing.history.entries
    before_cursor = editing.history.cursor
    before_saved_cursor = editing.history.saved_cursor
    storage.fail_next(phase, code=code)

    with pytest.raises(ProjectStorageError) as raised:
        session.save_project()

    assert raised.value.code is code
    assert _active_truth(session.state) == _active_truth(before)
    assert session.state.last_error is not None
    assert session.state.last_error.code == code.value
    assert project.to_dict() == before_project
    assert editing.history.entries == before_entries
    assert editing.history.cursor == before_cursor
    assert editing.history.saved_cursor == before_saved_cursor == 0
    assert storage.read_file(path) == old_bytes


def test_save_rejects_wrong_operation_receipt_without_advancing_baseline(
    tmp_path: Path,
) -> None:
    path = tmp_path / "wrong-operation.movix"
    storage = _ReceiptMutatingStorage(
        {path: _project_bytes(make_linked_av_scenario().project)},
        lambda receipt: replace(receipt, operation_id="stale-save-operation"),
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert session.state.status is DocumentStatus.READY
    assert session.state.is_dirty
    assert editing.history.saved_cursor == 0


@pytest.mark.parametrize("mismatch", ["hash", "replace", "target"])
def test_save_rejects_mismatched_receipt_without_advancing_baseline(
    tmp_path: Path,
    mismatch: str,
) -> None:
    path = tmp_path / f"wrong-{mismatch}.movix"

    def mutate(receipt: ProjectPublicationReceipt) -> ProjectPublicationReceipt:
        if mismatch == "hash":
            return replace(receipt, published_sha256="0" * 64)
        if mismatch == "replace":
            return replace(receipt, replace_existing=False)
        return replace(
            receipt,
            target=receipt.target.with_name("different-target.movix"),
        )

    storage = _ReceiptMutatingStorage(
        {path: _project_bytes(make_linked_av_scenario().project)},
        mutate,
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted

    with pytest.raises(ProjectStorageError) as raised:
        session.save_project()

    assert raised.value.code is ProjectStorageErrorCode.VERIFY_FAILED
    assert session.state.status is DocumentStatus.READY
    assert session.state.is_dirty
    assert editing.history.saved_cursor == 0


def test_save_rejects_stale_session_receipt_without_advancing_baseline(
    tmp_path: Path,
) -> None:
    path = tmp_path / "stale-session.movix"
    storage = _StaleSessionReceiptStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(
        storage=storage,
        session_id_factory=_IdentityFactory("original-session"),
    )
    storage.session = session
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert session.state.status is DocumentStatus.READY
    assert session.state.session_id == "replacement-session"
    assert session.state.is_dirty
    assert editing.history.saved_cursor == 0


def test_save_does_not_resolve_paths_after_publish_returns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "post-publish-save.movix"
    storage = _PostPublishResolveGuardStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    original_resolve = Path.resolve

    def guard_resolve(value: Path, strict: bool = False) -> Path:
        if storage.publish_returned:
            raise AssertionError("Path.resolve called after Save publication")
        return original_resolve(value, strict=strict)

    monkeypatch.setattr(Path, "resolve", guard_resolve)

    saved = session.save_project()

    assert storage.publish_returned
    assert saved.status is DocumentStatus.READY
    assert not saved.is_dirty
    assert storage.read_file(path)


def test_timeline_edit_undo_redo_refresh_full_snapshot_dirty_and_revision(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    editing = session.timeline_edit_session
    assert editing is not None
    clean = session.state

    moved = editing.move("clip-video-left", new_start=Time.seconds(1))
    dirty = session.state
    undone = editing.undo()
    clean_again = session.state
    redone = editing.redo()
    dirty_again = session.state

    assert moved.accepted and undone.accepted and redone.accepted
    assert dirty.is_dirty
    assert dirty.project_revision == clean.project_revision + 1
    assert not clean_again.is_dirty
    assert clean_again.project_revision == dirty.project_revision + 1
    assert dirty_again.is_dirty
    assert dirty_again.project_revision == clean_again.project_revision + 1
    assert clean.state_revision < dirty.state_revision
    assert dirty.state_revision < clean_again.state_revision
    assert clean_again.state_revision < dirty_again.state_revision


def test_redo_branch_change_refreshes_semantics_instead_of_copying_cursor_dirty(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    editing = session.timeline_edit_session
    assert editing is not None

    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    first_branch_revision = session.state.project_revision
    assert editing.undo().accepted
    assert not session.state.is_dirty
    assert editing.move("clip-video-left", new_start=Time.seconds(2)).accepted

    assert session.state.is_dirty
    assert not editing.can_redo
    assert editing.history.cursor == 1
    assert session.state.project_revision == first_branch_revision + 2


def test_non_history_project_mutation_is_dirty_with_unchanged_history_cursor(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    cursor = editing.history.cursor
    before = session.state

    session.guard_persistent_mutation()
    assert session.state == before
    project.create_timeline(name="Secondary", edit_rate=FrameRate(30, 1))
    changed = session.refresh_project_state()

    assert changed
    assert editing.history.cursor == cursor
    assert session.state.is_dirty
    assert session.state.project_revision == before.project_revision + 1


def test_non_persistent_observation_refresh_is_a_snapshot_no_op(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    before = session.state
    observation = {
        "selection": "clip-video-left",
        "playhead": Time.seconds(2),
        "theme": "dark",
        "preview_generation": 4,
    }
    observation.update(selection=None, theme="light", preview_generation=5)

    changed = session.refresh_project_state()

    assert observation
    assert not changed
    assert session.state == before


def test_document_state_does_not_leak_project_snapshot_history_or_platform_objects(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)

    names = {field.name for field in fields(session.state)}

    assert names == {
        "status",
        "state_revision",
        "session_id",
        "operation_id",
        "project_id",
        "timeline_id",
        "display_name",
        "path",
        "source_kind",
        "observed_schema",
        "project_revision",
        "is_dirty",
        "last_error",
    }
    assert not any(
        isinstance(value, Project) for value in _state_values(session.state)
    )
    assert not any(
        isinstance(value, bytes) for value in _state_values(session.state)
    )


def test_timeline_coordinator_can_share_the_document_owned_history_and_callback(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id=session.state.timeline_id,
        editing_session=editing,
    )

    result = coordinator.apply_move_intent(
        MoveClipIntent("clip-video-left", Time.seconds(1))
    )

    assert result.accepted
    assert coordinator.editing_session is editing
    assert coordinator.editing_session.history is editing.history
    assert len(editing.history.entries) == 1
    assert session.state.is_dirty


def test_state_revision_is_monotonic_across_open_and_persistent_change(
    tmp_path: Path,
) -> None:
    path = tmp_path / "project.movix"
    storage = _ObservingStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    storage.session = session
    initial_revision = session.state.state_revision

    ready = session.open_project(OpenProjectRequest(path))
    opening = storage.observed_states[0]
    editing = session.timeline_edit_session
    assert editing is not None
    editing.move("clip-video-left", new_start=Time.seconds(1))
    edited = session.state

    assert initial_revision < opening.state_revision < ready.state_revision
    assert ready.state_revision < edited.state_revision


def test_refresh_without_active_project_uses_structured_error() -> None:
    session = DocumentSession(storage=FakeProjectStorage())

    with pytest.raises(DocumentSessionError) as raised:
        session.refresh_project_state()

    assert raised.value.code is DocumentSessionErrorCode.NO_ACTIVE_PROJECT


def _open_linked_session(tmp_path: Path) -> DocumentSession:
    path = tmp_path / "linked.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    return session


def _project_bytes(project: Project) -> bytes:
    return json.dumps(project.to_dict(), ensure_ascii=False, indent=2).encode("utf-8")


def _project_with_identity(project_id: str) -> Project:
    document = make_linked_av_scenario().project.to_dict()
    document["id"] = project_id
    document["name"] = project_id
    return Project.from_dict(document)


def _active_truth(state: DocumentState) -> tuple[object, ...]:
    return (
        state.status,
        state.session_id,
        state.project_id,
        state.timeline_id,
        state.display_name,
        state.path,
        state.source_kind,
        state.observed_schema,
        state.project_revision,
        state.is_dirty,
    )


def _state_values(state: DocumentState) -> tuple[object, ...]:
    return tuple(getattr(state, field.name) for field in fields(state))
