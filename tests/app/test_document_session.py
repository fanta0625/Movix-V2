from __future__ import annotations

import gc
import json
import weakref
from collections.abc import Callable
from dataclasses import FrozenInstanceError, fields, replace
from pathlib import Path
from threading import Event, enumerate as enumerate_threads

import movix.app as app
import pytest

from movix.app import (
    AVPreviewCoordinator,
    CloseProjectRequest,
    DocumentExportLifecyclePort,
    DocumentPreviewLifecyclePort,
    DocumentSession,
    DocumentSessionError,
    DocumentSessionErrorCode,
    DocumentSourceKind,
    DocumentState,
    DocumentStatus,
    ExitApplicationRequest,
    ExitExportAction,
    FakeAudioDecoder,
    FakeAudioDevice,
    FakeProjectStorage,
    FakePlaybackClock,
    FakeVideoDecoder,
    NewProjectRequest,
    OpenProjectRequest,
    ProjectLoadRequest,
    ProjectPublicationReceipt,
    ProjectPublishRequest,
    ProjectStorageDiagnostic,
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    PlaybackStatus,
    SaveAsProjectRequest,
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
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportCoordinator,
    ExportPhase,
    ExportPresetId,
    ExportStatus,
    LIBX264_REFERENCE_V1,
    STANDARD_H264_SDR_V1,
    SourceRevisionContext,
)
from movix.ui import MoveClipIntent

from tests.core.support import make_linked_av_scenario
from tests.export.support import make_export_scenario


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
    def __init__(
        self,
        wrong_target: Path,
        files: dict[Path, bytes] | None = None,
    ) -> None:
        super().__init__(files)
        self._wrong_target = wrong_target

    def publish(self, request: ProjectPublishRequest):
        receipt = super().publish(request)
        return replace(receipt, target=self._wrong_target)


class _ExactPublishFailureStorage(FakeProjectStorage):
    def __init__(self, error: ProjectStorageError) -> None:
        super().__init__()
        self.error = error

    def publish(self, request: ProjectPublishRequest):
        del request
        raise self.error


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


class _SwitchHookStorage(FakeProjectStorage):
    def __init__(self, files: dict[Path, bytes] | None = None) -> None:
        super().__init__(files)
        self.load_calls = 0
        self.publish_calls = 0
        self.after_load: Callable[[], None] | None = None
        self.after_publish: Callable[[], None] | None = None

    def load_candidate(self, request: ProjectLoadRequest):
        self.load_calls += 1
        candidate = super().load_candidate(request)
        if self.after_load is not None:
            self.after_load()
        return candidate

    def publish(self, request: ProjectPublishRequest):
        self.publish_calls += 1
        receipt = super().publish(request)
        if self.after_publish is not None:
            self.after_publish()
        return receipt


class _LifecycleExport:
    def __init__(
        self,
        events: list[str],
        *,
        active: bool = False,
        active_observations: list[object] | None = None,
        cancel_failures: int = 0,
        close_failures: int = 0,
        on_cancel: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self.events = events
        self.active = active
        self.active_observations = active_observations
        self.cancel_failures = cancel_failures
        self.close_failures = close_failures
        self.on_cancel = on_cancel
        self.on_close = on_close
        self.active_queries = 0
        self.cancel_calls = 0
        self.close_calls = 0
        self.receipt: object | None = None

    @property
    def has_active_job(self) -> bool:
        self.active_queries += 1
        if self.active_observations:
            observation = self.active_observations.pop(0)
            if isinstance(observation, Exception):
                raise observation
            return observation  # type: ignore[return-value]
        return self.active

    def close(self) -> object:
        self.close_calls += 1
        self.events.append("export")
        if self.on_close is not None:
            self.on_close()
        if self.close_failures:
            self.close_failures -= 1
            raise RuntimeError("injected export close failure")
        self.receipt = None
        return object()

    def cancel(self) -> object:
        self.cancel_calls += 1
        self.events.append("cancel")
        if self.on_cancel is not None:
            self.on_cancel()
        if self.cancel_failures:
            self.cancel_failures -= 1
            raise RuntimeError("injected export cancel failure")
        return object()


class _LifecyclePreview:
    def __init__(
        self,
        events: list[str],
        *,
        close_failures: int = 0,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self.events = events
        self.close_failures = close_failures
        self.on_close = on_close
        self.close_calls = 0

    def close(self) -> object:
        self.close_calls += 1
        self.events.append("preview")
        if self.on_close is not None:
            self.on_close()
        if self.close_failures:
            self.close_failures -= 1
            raise RuntimeError("injected preview close failure")
        return object()


class _EventGatedTerminalBackend:
    """Keep one real ExportCoordinator worker active until the test releases it."""

    def __init__(self) -> None:
        self.started = Event()
        self.release = Event()
        self.cancel_calls = 0
        self.close_calls = 0

    def run(self, request: object, callbacks: object) -> object:
        del request
        self.started.set()
        if not self.release.wait(timeout=2):
            raise RuntimeError("event-gated export backend timed out")
        if callbacks.cancelled():  # type: ignore[attr-defined]
            raise ExportBackendError(
                ExportBackendErrorCode.CANCELLED,
                "Event-gated export accepted cancellation",
                ExportPhase.RENDER,
            )
        raise ExportBackendError(
            ExportBackendErrorCode.ENCODE_FAILED,
            "Event-gated export reached its deterministic terminal state",
            ExportPhase.RENDER,
        )

    def cancel(self, job_id: str) -> None:
        assert job_id
        self.cancel_calls += 1

    def close(self) -> None:
        self.close_calls += 1


def test_document_session_error_codes_cover_all_project_storage_codes() -> None:
    assert len(ProjectStorageErrorCode) == 15
    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert app.DocumentSessionErrorCode is DocumentSessionErrorCode
    assert not hasattr(DocumentSessionErrorCode, "STORAGE_FAILURE")

    for storage_code in ProjectStorageErrorCode:
        document_code = DocumentSessionErrorCode(storage_code.value)
        assert document_code.name == storage_code.name
        assert document_code.value == storage_code.value


def test_storage_failure_wrapper_preserves_fields_cause_and_diagnostics(
    tmp_path: Path,
) -> None:
    target = tmp_path / "wrapped.movix"
    diagnostic = ProjectStorageDiagnostic(
        code="document_cleanup_failed",
        message="temporary cleanup failed",
        phase=ProjectStoragePhase.CLEANUP,
        path=tmp_path / "owned.tmp",
    )
    storage_error = ProjectStorageError(
        code=ProjectStorageErrorCode.REPLACE_FAILED,
        message="publication failed with complete context",
        phase=ProjectStoragePhase.PUBLISH,
        operation_id="wrapped-publication",
        path=target,
        cause_code="winerror_32",
        cause_path="replace.target",
        details=(("attempt", "replace"), ("platform", "windows")),
        diagnostics=(diagnostic,),
    )
    session = DocumentSession(
        storage=_ExactPublishFailureStorage(storage_error),
        operation_id_factory=_IdentityFactory("wrapped-publication"),
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Wrapped", replace_existing=True)
        )

    wrapped = raised.value
    assert (
        wrapped.code,
        wrapped.message,
        wrapped.phase,
        wrapped.operation_id,
        wrapped.path,
        wrapped.cause_code,
        wrapped.cause_path,
        wrapped.details,
    ) == (
        DocumentSessionErrorCode.REPLACE_FAILED,
        storage_error.message,
        storage_error.phase.value,
        storage_error.operation_id,
        storage_error.path,
        storage_error.cause_code,
        storage_error.cause_path,
        storage_error.details,
    )
    assert wrapped.__cause__ is storage_error
    assert storage_error.diagnostics == (diagnostic,)
    assert not hasattr(wrapped, "diagnostics")
    assert all(key != "diagnostics" for key, _value in wrapped.details)
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.state.operation_id is None
    assert session.current_project is None
    last_error = session.state.last_error
    assert last_error is not None and not isinstance(last_error, Exception)
    assert (
        last_error.code,
        last_error.message,
        last_error.phase,
        last_error.operation_id,
        last_error.path,
        last_error.cause_code,
        last_error.cause_path,
        last_error.details,
    ) == (
        storage_error.code.value,
        storage_error.message,
        storage_error.phase.value,
        storage_error.operation_id,
        storage_error.path,
        storage_error.cause_code,
        storage_error.cause_path,
        storage_error.details,
    )


def test_storage_failure_with_stale_operation_keeps_original_error_as_cause(
    tmp_path: Path,
) -> None:
    target = tmp_path / "stale-storage.movix"
    storage_error = ProjectStorageError(
        code=ProjectStorageErrorCode.WRITE_FAILED,
        message="stale storage result",
        phase=ProjectStoragePhase.WRITE,
        operation_id="wrong-storage-operation",
        path=target,
    )
    session = DocumentSession(
        storage=_ExactPublishFailureStorage(storage_error),
        operation_id_factory=_IdentityFactory("current-document-operation"),
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Stale", replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert raised.value.operation_id == "current-document-operation"
    assert raised.value.__cause__ is storage_error
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.state.operation_id is None
    assert session.state.last_error is None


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

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Replacement", replace_existing=True)
        )

    assert raised.value.code is DocumentSessionErrorCode(code.value)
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

    with pytest.raises(DocumentSessionError):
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

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "No Clobber", replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.TARGET_EXISTS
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
    with pytest.raises(DocumentSessionError):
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

    with pytest.raises(DocumentSessionError):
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

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Wrong receipt", replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.VERIFY_FAILED
    assert raised.value.phase == ProjectStoragePhase.PUBLISH.value
    assert isinstance(raised.value.__cause__, ProjectStorageError)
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

    with pytest.raises(DocumentSessionError) as raised:
        session.open_project(OpenProjectRequest(bad_path))

    after = session.state
    assert raised.value.code is DocumentSessionErrorCode(expected_code)
    assert isinstance(raised.value.__cause__, ProjectStorageError)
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
    with pytest.raises(DocumentSessionError):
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


# ---------------------------------------------------------------------------
# New/Open document switch child lifecycle (Batch C2c1)
# ---------------------------------------------------------------------------


def test_document_switch_continuation_is_public_on_exported_session(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)

    assert callable(DocumentSession.continue_document_switch)
    with pytest.raises(DocumentSessionError) as raised:
        session.continue_document_switch()

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_ACTIVE


@pytest.mark.parametrize("kind", ["new", "open"])
def test_switch_active_export_gate_precedes_snapshot_identity_io_and_children(
    tmp_path: Path,
    kind: str,
) -> None:
    old_path = tmp_path / f"{kind}-active-old.movix"
    candidate_path = tmp_path / f"{kind}-active-candidate.movix"
    files = {old_path: _project_bytes(make_linked_av_scenario().project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity("active-candidate")
        )
    storage = FakeProjectStorage(files)
    operation_ids = _IdentityFactory("open-old", "must-not-consume")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(old_path))
    export = _LifecycleExport([], active=True)
    preview = _LifecyclePreview([])
    session_id = session.state.session_id
    project = session.current_project
    assert session_id is not None and project is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    project.create_timeline(name="Unobserved", edit_rate=FrameRate(30, 1))
    active_before = session._active  # type: ignore[attr-defined]
    before = session.state
    effects = storage.effects

    with pytest.raises(DocumentSessionError) as raised:
        _invoke_document_switch(session, kind, candidate_path)

    assert raised.value.code is DocumentSessionErrorCode.EXPORT_ACTIVE
    assert session.state == before
    assert session._active is active_before  # type: ignore[attr-defined]
    assert operation_ids.calls == 1
    assert storage.effects == effects
    assert export.active_queries == 1
    assert export.cancel_calls == export.close_calls == 0
    assert preview.close_calls == 0


@pytest.mark.parametrize("kind", ["new", "open"])
@pytest.mark.parametrize(
    "observation",
    [RuntimeError("activity failed"), object()],
    ids=["raises", "non-bool"],
)
def test_switch_export_activity_observation_failure_is_atomic(
    tmp_path: Path,
    kind: str,
    observation: object,
) -> None:
    old_path = tmp_path / f"{kind}-query-old.movix"
    candidate_path = tmp_path / f"{kind}-query-candidate.movix"
    files = {old_path: _project_bytes(make_linked_av_scenario().project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity("query-candidate")
        )
    storage = FakeProjectStorage(files)
    operation_ids = _IdentityFactory("open-query", "must-not-consume")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(old_path))
    export = _LifecycleExport([], active_observations=[observation])
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=export)
    before = session.state
    effects = storage.effects

    with pytest.raises(DocumentSessionError) as raised:
        _invoke_document_switch(session, kind, candidate_path)

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert session.state == before
    assert storage.effects == effects
    assert operation_ids.calls == 1
    assert export.active_queries == 1
    assert export.cancel_calls == export.close_calls == 0


@pytest.mark.parametrize("kind", ["new", "open"])
def test_switch_accepts_uncached_snapshot_before_dirty_confirmation(
    tmp_path: Path,
    kind: str,
) -> None:
    old_path = tmp_path / f"{kind}-dirty-old.movix"
    candidate_path = tmp_path / f"{kind}-dirty-candidate.movix"
    files = {old_path: _project_bytes(make_linked_av_scenario().project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity("dirty-candidate")
        )
    storage = FakeProjectStorage(files)
    operation_ids = _IdentityFactory("open-dirty", "must-not-consume")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(old_path))
    project = session.current_project
    export = _LifecycleExport([])
    session_id = session.state.session_id
    assert project is not None and session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=export)
    before = session.state
    effects = storage.effects
    project.create_timeline(name="Uncached", edit_rate=FrameRate(30, 1))

    with pytest.raises(DocumentSessionError) as raised:
        _invoke_document_switch(session, kind, candidate_path)

    after = session.state
    assert raised.value.code is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    assert after.status is DocumentStatus.READY
    assert after.operation_id is None and after.is_dirty
    assert after.project_revision == before.project_revision + 1
    assert after.state_revision == before.state_revision + 1
    assert storage.effects == effects
    assert operation_ids.calls == 1
    assert export.active_queries == 1
    assert export.cancel_calls == export.close_calls == 0


@pytest.mark.parametrize("kind", ["new", "open"])
def test_discard_candidate_failure_preserves_old_session_and_children(
    tmp_path: Path,
    kind: str,
) -> None:
    old_path = tmp_path / f"{kind}-failure-old.movix"
    candidate_path = tmp_path / f"{kind}-failure-candidate.movix"
    files = {old_path: _project_bytes(make_linked_av_scenario().project)}
    if kind == "open":
        files[candidate_path] = b"bad-json"
    storage = FakeProjectStorage(files)
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    export = _LifecycleExport([])
    preview = _LifecyclePreview([])
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    if kind == "new":
        storage.fail_next(ProjectStoragePhase.WRITE)
    before = session.state
    before_project = project.to_dict()
    before_history = editing.history.entries

    with pytest.raises(DocumentSessionError):
        _invoke_document_switch(
            session,
            kind,
            candidate_path,
            discard_dirty=True,
        )

    assert _active_truth(session.state) == _active_truth(before)
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert project.to_dict() == before_project
    assert editing.history.entries == before_history
    assert export.active_queries == 1
    assert export.cancel_calls == export.close_calls == 0
    assert preview.close_calls == 0


def test_new_rejects_normalized_active_path_before_publication_or_child_close(
    tmp_path: Path,
) -> None:
    path = tmp_path / "same-active.movix"
    normalized_alias = tmp_path / "missing-parent" / ".." / path.name
    storage = _SwitchHookStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    export = _LifecycleExport([])
    preview = _LifecyclePreview([])
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(
                normalized_alias,
                "Same path",
                replace_existing=True,
            )
        )

    assert raised.value.code is DocumentSessionErrorCode.INVALID_PATH
    assert dict(raised.value.details)["reason"] == "target_is_active_document"
    assert storage.publish_calls == 0
    assert export.close_calls == preview.close_calls == 0


@pytest.mark.parametrize(
    "failure_kind",
    ["parse", "schema", "main_timeline"],
)
def test_open_candidate_validation_failures_do_not_close_old_children(
    tmp_path: Path,
    failure_kind: str,
) -> None:
    old_path = tmp_path / f"{failure_kind}-old.movix"
    candidate_path = tmp_path / f"{failure_kind}-candidate.movix"
    if failure_kind == "parse":
        payload = b"not-json"
    elif failure_kind == "schema":
        payload = json.dumps(
            {"schema": "movix.project.v999"}
        ).encode("utf-8")
    else:
        missing_main = Project.create(name="Missing main")
        missing_main.create_timeline(
            name="Unused",
            edit_rate=FrameRate(24, 1),
        )
        payload = _project_bytes(missing_main)
    storage = FakeProjectStorage(
        {
            old_path: _project_bytes(make_linked_av_scenario().project),
            candidate_path: payload,
        }
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    export = _LifecycleExport([])
    preview = _LifecyclePreview([])
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError):
        session.open_project(OpenProjectRequest(candidate_path))

    assert session.state.status is DocumentStatus.READY
    assert session.state.path == old_path
    assert session.current_project is old_project
    assert session.timeline_edit_session is old_editing
    assert export.close_calls == preview.close_calls == 0


@pytest.mark.parametrize("mismatch", ["operation", "hash", "replace", "target"])
def test_new_receipt_port_violation_keeps_old_children_and_published_target(
    tmp_path: Path,
    mismatch: str,
) -> None:
    """A forged receipt is a port violation after publication, not a normal
    publication failure. The app rejects activation but cannot roll back the
    target that storage already committed.
    """
    old_path = tmp_path / f"forged-{mismatch}-old.movix"
    target = tmp_path / f"forged-{mismatch}-target.movix"

    def mutate(receipt: ProjectPublicationReceipt) -> ProjectPublicationReceipt:
        if mismatch == "operation":
            return replace(receipt, operation_id="stale-new-operation")
        if mismatch == "hash":
            return replace(receipt, published_sha256="0" * 64)
        if mismatch == "replace":
            return replace(receipt, replace_existing=not receipt.replace_existing)
        return replace(
            receipt,
            target=receipt.target.with_name("forged-different-target.movix"),
        )

    old_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = _ReceiptMutatingStorage({old_path: old_bytes}, mutate)
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    export = _LifecycleExport([])
    preview = _LifecyclePreview([])
    session_id = session.state.session_id
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    assert (
        session_id is not None
        and old_project is not None
        and old_editing is not None
    )
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    before = session.state
    history_before = old_editing.history.entries

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Forged", replace_existing=False)
        )

    if mismatch == "operation":
        assert isinstance(raised.value, DocumentSessionError)
        assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
        assert raised.value.phase == "accept_result"
        assert session.state.last_error == before.last_error
    else:
        assert raised.value.code is DocumentSessionErrorCode.VERIFY_FAILED
        assert raised.value.phase == ProjectStoragePhase.PUBLISH.value
        assert isinstance(raised.value.__cause__, ProjectStorageError)
        assert session.state.last_error is not None
        assert (
            session.state.last_error.code
            == ProjectStorageErrorCode.VERIFY_FAILED.value
        )
    assert session.state.status is DocumentStatus.READY
    assert session.state.session_id == before.session_id
    assert session.state.path == old_path
    assert session.current_project is old_project
    assert session.timeline_edit_session is old_editing
    assert old_editing.history.entries == history_before
    assert target in storage.paths
    assert storage.read_file(target)
    assert storage.read_file(old_path) == old_bytes
    assert export.active_queries == 1
    assert export.cancel_calls == 0
    assert export.close_calls == preview.close_calls == 0


def test_open_candidate_preparation_failure_does_not_close_old_children(
    tmp_path: Path,
) -> None:
    old_path = tmp_path / "prepare-old.movix"
    candidate_path = tmp_path / "prepare-candidate.movix"
    storage = FakeProjectStorage(
        {
            old_path: _project_bytes(make_linked_av_scenario().project),
            candidate_path: _project_bytes(
                _project_with_identity("prepare-candidate")
            ),
        }
    )
    session = DocumentSession(
        storage=storage,
        session_id_factory=_IdentityFactory("old-session", ""),
    )
    session.open_project(OpenProjectRequest(old_path))
    export = _LifecycleExport([])
    preview = _LifecyclePreview([])
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.open_project(OpenProjectRequest(candidate_path))

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert session.state.status is DocumentStatus.READY
    assert session.state.path == old_path
    assert export.close_calls == preview.close_calls == 0


@pytest.mark.parametrize("kind", ["new", "open"])
def test_candidate_export_race_stays_opening_and_continuation_does_no_io(
    tmp_path: Path,
    kind: str,
) -> None:
    old_path = tmp_path / f"{kind}-race-old.movix"
    candidate_path = tmp_path / f"{kind}-race-candidate.movix"
    files = {old_path: _project_bytes(make_linked_av_scenario().project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity("race-candidate")
        )
    storage = _SwitchHookStorage(files)
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    baseline_loads = storage.load_calls
    export = _LifecycleExport([])
    preview = _LifecyclePreview([])
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        export=export,
        preview=preview,
    )
    if kind == "new":
        storage.after_publish = lambda: setattr(export, "active", True)
    else:
        storage.after_load = lambda: setattr(export, "active", True)

    with pytest.raises(DocumentSessionError) as raised:
        _invoke_document_switch(session, kind, candidate_path)

    pending_state = session.state
    details = dict(raised.value.details)
    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert pending_state.status is DocumentStatus.OPENING
    assert pending_state.path == old_path
    assert details["purpose"] == f"{kind}_project"
    assert details["switch_step"] == "export"
    assert details["child_kind"] == "export"
    assert details["reason"] == "export_became_active"
    assert details["publication_committed"] == (
        "true" if kind == "new" else "false"
    )
    assert details["candidate_path"] == str(candidate_path)
    calls = (storage.load_calls, storage.publish_calls)
    with pytest.raises(DocumentSessionError) as still_active:
        session.continue_document_switch()
    assert still_active.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state == pending_state
    assert (storage.load_calls, storage.publish_calls) == calls
    assert export.cancel_calls == export.close_calls == preview.close_calls == 0

    export.active = False
    ready = session.continue_document_switch()

    assert ready.status is DocumentStatus.READY
    assert ready.path == candidate_path
    assert storage.load_calls == baseline_loads + int(kind == "open")
    assert storage.publish_calls == int(kind == "new")
    assert export.cancel_calls == 0
    assert export.close_calls == preview.close_calls == 1
    if kind == "new":
        assert candidate_path in storage.paths


@pytest.mark.parametrize("kind", ["new", "open"])
@pytest.mark.parametrize(
    "observation",
    [RuntimeError("post-candidate query failed"), object()],
    ids=["raises", "non-bool"],
)
def test_post_candidate_export_observation_failure_is_retryable_without_io(
    tmp_path: Path,
    kind: str,
    observation: object,
) -> None:
    old_path = tmp_path / f"{kind}-post-query-old.movix"
    candidate_path = tmp_path / f"{kind}-post-query-candidate.movix"
    files = {old_path: _project_bytes(make_linked_av_scenario().project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity("post-query-candidate")
        )
    storage = _SwitchHookStorage(files)
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    baseline_loads = storage.load_calls
    export = _LifecycleExport(
        [],
        active_observations=[False, observation],
    )
    preview = _LifecyclePreview([])
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        _invoke_document_switch(session, kind, candidate_path)

    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    details = dict(raised.value.details)
    assert details["switch_step"] == "export"
    assert details["child_kind"] == "export"
    assert details["reason"] == "active_query_failed"
    assert session.state.status is DocumentStatus.OPENING
    assert session.state.path == old_path
    assert export.close_calls == preview.close_calls == 0
    candidate_calls = (storage.load_calls, storage.publish_calls)

    ready = session.continue_document_switch()

    assert ready.status is DocumentStatus.READY
    assert ready.path == candidate_path
    assert (storage.load_calls, storage.publish_calls) == candidate_calls
    assert storage.load_calls == baseline_loads + int(kind == "open")
    assert storage.publish_calls == int(kind == "new")
    assert export.close_calls == preview.close_calls == 1


@pytest.mark.parametrize("kind", ["new", "open"])
@pytest.mark.parametrize("failing_child", ["export", "preview"])
def test_switch_child_failure_retries_only_remaining_steps_and_candidate_io_once(
    tmp_path: Path,
    kind: str,
    failing_child: str,
) -> None:
    old_path = tmp_path / f"{kind}-{failing_child}-old.movix"
    candidate_path = tmp_path / f"{kind}-{failing_child}-candidate.movix"
    files = {old_path: _project_bytes(make_linked_av_scenario().project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity(f"{failing_child}-candidate")
        )
    storage = _SwitchHookStorage(files)
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    baseline_loads = storage.load_calls
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    old_session_id = session.state.session_id
    events: list[str] = []
    export = _LifecycleExport(
        events,
        close_failures=int(failing_child == "export"),
    )
    preview = _LifecyclePreview(
        events,
        close_failures=int(failing_child == "preview"),
    )
    session.attach_child_coordinators(
        session_id=old_session_id or "",
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        _invoke_document_switch(session, kind, candidate_path)

    details = dict(raised.value.details)
    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state.status is DocumentStatus.OPENING
    assert session.state.session_id == old_session_id
    assert session.current_project is old_project
    assert session.timeline_edit_session is old_editing
    assert details["purpose"] == f"{kind}_project"
    assert details["child_kind"] == failing_child
    assert details["reason"] == "close_failed"
    assert details["publication_committed"] == (
        "true" if kind == "new" else "false"
    )
    calls = (storage.load_calls, storage.publish_calls)
    if kind == "new":
        assert candidate_path in storage.paths
        assert storage.publish_calls == 1
    if failing_child == "preview":
        assert export.close_calls == 1

    ready = session.continue_document_switch()

    assert ready.status is DocumentStatus.READY
    assert ready.path == candidate_path
    assert (storage.load_calls, storage.publish_calls) == calls
    assert storage.load_calls == baseline_loads + int(kind == "open")
    assert storage.publish_calls == int(kind == "new")
    assert export.cancel_calls == 0
    assert export.close_calls == 1 + int(failing_child == "export")
    assert preview.close_calls == 1 + int(failing_child == "preview")


def test_preview_pending_releases_successfully_closed_export_reference(
    tmp_path: Path,
) -> None:
    old_path = tmp_path / "release-export-old.movix"
    target = tmp_path / "release-export-target.movix"
    storage = FakeProjectStorage(
        {old_path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    export = _LifecycleExport([])
    preview = _LifecyclePreview([], close_failures=1)
    export_ref = weakref.ref(export)
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError):
        session.new_project(
            NewProjectRequest(target, "Release", replace_existing=False)
        )

    pending = session._pending_switch  # type: ignore[attr-defined]
    assert pending is not None
    assert pending.step.value == "preview"
    assert pending.export is None
    assert pending.origin.export is None
    del export
    gc.collect()
    assert export_ref() is None

    assert session.continue_document_switch().status is DocumentStatus.READY


def test_switch_and_close_exit_continuations_cannot_cross_purposes(
    tmp_path: Path,
) -> None:
    switch_path = tmp_path / "cross-switch.movix"
    switch_session = _open_linked_session(tmp_path)
    switch_export = _LifecycleExport([], active=False)
    switch_session.attach_child_coordinators(
        session_id=switch_session.state.session_id or "",
        export=switch_export,
    )
    switch_export.active_observations = [False, True]
    with pytest.raises(DocumentSessionError):
        switch_session.new_project(
            NewProjectRequest(switch_path, "Cross", replace_existing=False)
        )
    calls_before = switch_export.close_calls

    for continuation, expected in (
        (switch_session.continue_close_project, "close_project"),
        (switch_session.continue_exit_application, "exit_application"),
    ):
        with pytest.raises(DocumentSessionError) as raised:
            continuation()
        assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
        details = dict(raised.value.details)
        assert details["expected_purpose"] == expected
        assert details["actual_purpose"] == "new_project"
        assert switch_export.close_calls == calls_before

    close_session = _open_linked_session(tmp_path)
    close_export = _LifecycleExport([], close_failures=1)
    close_session.attach_child_coordinators(
        session_id=close_session.state.session_id or "",
        export=close_export,
    )
    with pytest.raises(DocumentSessionError):
        close_session.close_project(CloseProjectRequest())
    with pytest.raises(DocumentSessionError) as close_cross:
        close_session.continue_document_switch()
    assert close_cross.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert dict(close_cross.value.details) == {
        "actual_purpose": "close_project",
        "expected_purpose": "document_switch",
    }

    exit_session = _open_linked_session(tmp_path)
    exit_export = _LifecycleExport([], active=True)
    exit_session.attach_child_coordinators(
        session_id=exit_session.state.session_id or "",
        export=exit_export,
    )
    exit_session.exit_application(
        ExitApplicationRequest(active_export_action=ExitExportAction.WAIT)
    )
    with pytest.raises(DocumentSessionError) as exit_cross:
        exit_session.continue_document_switch()
    assert exit_cross.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert dict(exit_cross.value.details) == {
        "actual_purpose": "exit_application",
        "expected_purpose": "document_switch",
    }


def test_stale_switch_operation_and_old_pending_cannot_affect_new_session(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    target = tmp_path / "stale-switch.movix"
    old_export = _LifecycleExport([], active_observations=[False, True])
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        export=old_export,
    )
    with pytest.raises(DocumentSessionError):
        session.new_project(
            NewProjectRequest(target, "Stale", replace_existing=False)
        )
    stale_pending = session._pending_switch  # type: ignore[attr-defined]
    assert stale_pending is not None
    operation_id = stale_pending.origin.operation_id
    session._operation_id = "replacement-operation"  # type: ignore[attr-defined]

    with pytest.raises(DocumentSessionError) as stale_operation:
        session.continue_document_switch()

    assert stale_operation.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert "expected_purpose" in dict(stale_operation.value.details)
    assert old_export.close_calls == 0
    session._operation_id = operation_id  # type: ignore[attr-defined]
    old_export.active = False
    ready = session.continue_document_switch()
    new_project = session.current_project
    assert ready.status is DocumentStatus.READY and new_project is not None
    new_export = _LifecycleExport([])
    session.attach_child_coordinators(
        session_id=ready.session_id or "",
        export=new_export,
    )
    old_calls = old_export.close_calls
    session._pending_switch = stale_pending  # type: ignore[attr-defined]
    session._operation_id = operation_id  # type: ignore[attr-defined]
    session._status = DocumentStatus.OPENING  # type: ignore[attr-defined]

    with pytest.raises(DocumentSessionError) as stale_session:
        session.continue_document_switch()

    assert stale_session.value.code is DocumentSessionErrorCode.OPERATION_STALE
    details = dict(stale_session.value.details)
    assert "expected_purpose" in details and "actual_purpose" in details
    assert session.current_project is new_project
    assert old_export.close_calls == old_calls
    assert new_export.close_calls == 0


@pytest.mark.parametrize("kind", ["new", "open"])
def test_successful_switch_closes_children_then_activates_fresh_history_and_stales_old_editing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    old_path = tmp_path / f"{kind}-success-old.movix"
    candidate_path = tmp_path / f"{kind}-success-candidate.movix"
    files = {old_path: _project_bytes(make_linked_av_scenario().project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity("success-candidate")
        )
    storage = FakeProjectStorage(files)
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    assert old_project is not None and old_editing is not None
    old_project_before = old_project.to_dict()
    events: list[str] = []
    export = _LifecycleExport(events)
    preview = _LifecyclePreview(events)
    export_ref = weakref.ref(export)
    preview_ref = weakref.ref(preview)
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        export=export,
        preview=preview,
    )
    original_commit = session._commit_document_switch  # type: ignore[attr-defined]

    def observe_activation(pending: object) -> None:
        events.append("activate")
        assert session.state.status is DocumentStatus.OPENING
        assert session.current_project is old_project
        assert session.timeline_edit_session is old_editing
        original_commit(pending)

    monkeypatch.setattr(session, "_commit_document_switch", observe_activation)

    ready = _invoke_document_switch(session, kind, candidate_path)

    assert ready.status is DocumentStatus.READY
    assert events == ["export", "preview", "activate"]
    assert session._pending_switch is None  # type: ignore[attr-defined]
    new_editing = session.timeline_edit_session
    assert new_editing is not None and new_editing is not old_editing
    assert new_editing.history.entries == ()
    assert new_editing.history.cursor == new_editing.history.saved_cursor == 0
    stale = old_editing.move("clip-video-left", new_start=Time.seconds(1))
    assert not stale.accepted
    assert isinstance(stale.error, EditingError)
    assert stale.error.code == DocumentSessionErrorCode.OPERATION_STALE.value
    assert old_project.to_dict() == old_project_before
    del export
    del preview
    gc.collect()
    assert export_ref() is None
    assert preview_ref() is None


# ---------------------------------------------------------------------------
# Real coordinator document switch integration (Batch C2c2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["new", "open"])
def test_real_export_coordinator_initial_switch_gate_is_atomic_and_non_blocking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    baseline_workers = {
        thread.ident
        for thread in enumerate_threads()
        if thread.name.startswith("movix-export")
    }
    scenario = make_export_scenario()
    old_path = tmp_path / f"real-initial-{kind}-old.movix"
    candidate_path = tmp_path / f"real-initial-{kind}-candidate.movix"
    files = {old_path: _project_bytes(scenario.project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity("real-initial-candidate")
        )
    storage = _SwitchHookStorage(files)
    operation_ids = _IdentityFactory("open-old", "must-not-consume")
    session_ids = _IdentityFactory("old-session", "must-not-consume")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
        session_id_factory=session_ids,
    )
    session.open_project(OpenProjectRequest(old_path))
    project = session.current_project
    editing = session.timeline_edit_session
    timeline_id = session.state.timeline_id
    session_id = session.state.session_id
    assert project is not None and editing is not None
    assert timeline_id is not None and session_id is not None
    coordinator, backend = _event_gated_export_coordinator(project, timeline_id)
    session.attach_child_coordinators(
        session_id=session_id,
        export=coordinator,
    )
    project.create_timeline(name="Unobserved", edit_rate=FrameRate(30, 1))
    active_before = session._active  # type: ignore[attr-defined]
    assert active_before is not None
    snapshot_before = active_before.current_snapshot
    baseline_before = active_before.saved_baseline
    before = session.state
    effects_before = storage.effects
    load_calls_before = storage.load_calls
    publish_calls_before = storage.publish_calls
    app_calls = {"cancel": 0, "wait": 0, "close": 0}
    original_wait = coordinator.wait_for_terminal
    original_close = coordinator.close

    def reject_cancel() -> object:
        app_calls["cancel"] += 1
        raise AssertionError("DocumentSession must not cancel a switch export")

    def reject_wait(timeout: float | None = None) -> object:
        del timeout
        app_calls["wait"] += 1
        raise AssertionError("DocumentSession must not wait for a switch export")

    def reject_close() -> object:
        app_calls["close"] += 1
        raise AssertionError("DocumentSession must not close an active export")

    monkeypatch.setattr(coordinator, "cancel", reject_cancel)
    monkeypatch.setattr(coordinator, "wait_for_terminal", reject_wait)
    monkeypatch.setattr(coordinator, "close", reject_close)
    try:
        coordinator.start(
            preset_id=ExportPresetId.LANDSCAPE_1080P_V0_1,
            target_path=str(tmp_path / f"real-initial-{kind}.mp4"),
            replace_existing=False,
        )
        assert backend.started.wait(timeout=2)

        with pytest.raises(DocumentSessionError) as raised:
            _invoke_document_switch(session, kind, candidate_path)

        assert raised.value.code is DocumentSessionErrorCode.EXPORT_ACTIVE
        assert session.state == before
        assert session._active is active_before  # type: ignore[attr-defined]
        assert active_before.current_snapshot is snapshot_before
        assert active_before.saved_baseline is baseline_before
        assert session.current_project is project
        assert session.timeline_edit_session is editing
        assert session._pending_switch is None  # type: ignore[attr-defined]
        assert operation_ids.calls == 1
        assert session_ids.calls == 1
        assert storage.effects == effects_before
        assert storage.load_calls == load_calls_before
        assert storage.publish_calls == publish_calls_before
        assert app_calls == {"cancel": 0, "wait": 0, "close": 0}
        assert backend.cancel_calls == backend.close_calls == 0
    finally:
        backend.release.set()
        try:
            if coordinator.has_active_job:
                original_wait(timeout=2)
        finally:
            if not coordinator.is_closed:
                original_close()

    assert coordinator.state.status is ExportStatus.CLOSED
    assert coordinator.retained_worker_count == 0
    assert backend.close_calls == 1
    remaining_workers = {
        thread.ident
        for thread in enumerate_threads()
        if thread.name.startswith("movix-export")
    }
    assert remaining_workers <= baseline_workers


@pytest.mark.parametrize("kind", ["new", "open"])
def test_real_export_coordinator_candidate_race_waits_for_terminal_then_switches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    baseline_workers = {
        thread.ident
        for thread in enumerate_threads()
        if thread.name.startswith("movix-export")
    }
    scenario = make_export_scenario()
    old_path = tmp_path / f"real-race-{kind}-old.movix"
    candidate_path = tmp_path / f"real-race-{kind}-candidate.movix"
    files = {old_path: _project_bytes(scenario.project)}
    if kind == "open":
        files[candidate_path] = _project_bytes(
            _project_with_identity("real-race-candidate")
        )
    storage = _SwitchHookStorage(files)
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    timeline_id = session.state.timeline_id
    session_id = session.state.session_id
    assert old_project is not None and old_editing is not None
    assert timeline_id is not None and session_id is not None
    old_state = session.state
    old_history = old_editing.history.entries
    coordinator, backend = _event_gated_export_coordinator(
        old_project,
        timeline_id,
    )
    preview = _LifecyclePreview([])
    session.attach_child_coordinators(
        session_id=session_id,
        export=coordinator,
        preview=preview,
    )
    baseline_loads = storage.load_calls
    app_calls = {"cancel": 0, "wait": 0, "close": 0}
    original_wait = coordinator.wait_for_terminal
    original_close = coordinator.close

    def reject_cancel() -> object:
        app_calls["cancel"] += 1
        raise AssertionError("DocumentSession must not cancel a switch export")

    def reject_wait(timeout: float | None = None) -> object:
        del timeout
        app_calls["wait"] += 1
        raise AssertionError("DocumentSession must not wait for a switch export")

    def observe_close() -> object:
        app_calls["close"] += 1
        if not backend.release.is_set():
            raise AssertionError("DocumentSession closed export before terminal")
        return original_close()

    monkeypatch.setattr(coordinator, "cancel", reject_cancel)
    monkeypatch.setattr(coordinator, "wait_for_terminal", reject_wait)
    monkeypatch.setattr(coordinator, "close", observe_close)

    def start_raced_export() -> None:
        coordinator.start(
            preset_id=ExportPresetId.LANDSCAPE_1080P_V0_1,
            target_path=str(tmp_path / f"real-race-{kind}.mp4"),
            replace_existing=False,
        )
        assert backend.started.wait(timeout=2)

    if kind == "new":
        storage.after_publish = start_raced_export
    else:
        storage.after_load = start_raced_export

    try:
        with pytest.raises(DocumentSessionError) as raised:
            _invoke_document_switch(session, kind, candidate_path)

        pending = session.state
        assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
        assert pending.status is DocumentStatus.OPENING
        assert pending.session_id == old_state.session_id
        assert pending.path == old_path
        assert pending.project_id == old_state.project_id
        assert pending.timeline_id == old_state.timeline_id
        assert pending.project_revision == old_state.project_revision
        assert pending.is_dirty == old_state.is_dirty
        assert session.current_project is old_project
        assert session.timeline_edit_session is old_editing
        assert old_editing.history.entries == old_history
        assert coordinator.has_active_job
        assert not coordinator.is_closed
        assert preview.close_calls == 0
        assert app_calls == {"cancel": 0, "wait": 0, "close": 0}
        candidate_calls = (storage.load_calls, storage.publish_calls)
        if kind == "new":
            assert candidate_path in storage.paths
            assert storage.publish_calls == 1
        else:
            assert storage.load_calls == baseline_loads + 1

        with pytest.raises(DocumentSessionError) as still_active:
            session.continue_document_switch()

        assert still_active.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
        assert session.state == pending
        assert (storage.load_calls, storage.publish_calls) == candidate_calls
        assert preview.close_calls == 0
        assert app_calls == {"cancel": 0, "wait": 0, "close": 0}
        assert backend.cancel_calls == backend.close_calls == 0

        backend.release.set()
        terminal = original_wait(timeout=2)
        assert terminal.status is ExportStatus.ERROR
        assert not coordinator.has_active_job

        ready = session.continue_document_switch()

        assert ready.status is DocumentStatus.READY
        assert ready.path == candidate_path
        assert ready.session_id != old_state.session_id
        assert (storage.load_calls, storage.publish_calls) == candidate_calls
        assert storage.publish_calls == int(kind == "new")
        assert storage.load_calls == baseline_loads + int(kind == "open")
        assert app_calls == {"cancel": 0, "wait": 0, "close": 1}
        assert backend.cancel_calls == 0
        assert backend.close_calls == 1
        assert preview.close_calls == 1
        assert coordinator.state.status is ExportStatus.CLOSED
        assert coordinator.retained_worker_count == 0
        if kind == "new":
            assert candidate_path in storage.paths
    finally:
        backend.release.set()
        try:
            if coordinator.has_active_job:
                original_wait(timeout=2)
        finally:
            if not coordinator.is_closed:
                original_close()

    remaining_workers = {
        thread.ident
        for thread in enumerate_threads()
        if thread.name.startswith("movix-export")
    }
    assert remaining_workers <= baseline_workers


@pytest.mark.parametrize("failing_resource", ["audio_decoder", "audio_device"])
def test_real_av_preview_partial_close_switch_retries_only_remaining_resources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failing_resource: str,
) -> None:
    old_path = tmp_path / f"preview-{failing_resource}-old.movix"
    target = tmp_path / f"preview-{failing_resource}-new.movix"
    storage = _SwitchHookStorage(
        {old_path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(old_path))
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    timeline_id = session.state.timeline_id
    old_session_id = session.state.session_id
    assert old_project is not None and old_editing is not None
    assert timeline_id is not None and old_session_id is not None
    old_project_before = old_project.to_dict()
    audio_decoder = FakeAudioDecoder()
    video_decoder = FakeVideoDecoder()
    audio_device = FakeAudioDevice()
    preview = AVPreviewCoordinator(
        project=old_project,
        timeline_id=timeline_id,
        clock=FakePlaybackClock(),
        audio_device=audio_device,
        audio_decoder=audio_decoder,
        video_decoder=video_decoder,
    )
    cancel_calls = {"audio": 0, "video": 0}
    close_calls = {"audio_decoder": 0, "video_decoder": 0, "audio_device": 0}
    failures = {failing_resource: 1}
    original_audio_cancel = audio_decoder.cancel
    original_video_cancel = video_decoder.cancel
    original_audio_close = audio_decoder.close
    original_video_close = video_decoder.close
    original_device_close = audio_device.close

    def cancel_audio(*, generation: int) -> None:
        cancel_calls["audio"] += 1
        original_audio_cancel(generation=generation)

    def cancel_video(*, generation: int) -> None:
        cancel_calls["video"] += 1
        original_video_cancel(generation=generation)

    def close_resource(name: str, close: Callable[[], None]) -> None:
        close_calls[name] += 1
        if failures.get(name, 0):
            failures[name] -= 1
            raise RuntimeError(f"injected {name} close failure")
        close()

    monkeypatch.setattr(audio_decoder, "cancel", cancel_audio)
    monkeypatch.setattr(video_decoder, "cancel", cancel_video)
    monkeypatch.setattr(
        audio_decoder,
        "close",
        lambda: close_resource("audio_decoder", original_audio_close),
    )
    monkeypatch.setattr(
        video_decoder,
        "close",
        lambda: close_resource("video_decoder", original_video_close),
    )
    monkeypatch.setattr(
        audio_device,
        "close",
        lambda: close_resource("audio_device", original_device_close),
    )
    session.attach_child_coordinators(
        session_id=old_session_id,
        preview=preview,
    )
    expected_close_calls = (
        {"audio_decoder": 2, "video_decoder": 1, "audio_device": 1}
        if failing_resource == "audio_decoder"
        else {"audio_decoder": 1, "video_decoder": 1, "audio_device": 2}
    )
    activation_calls = 0
    original_commit = session._commit_document_switch  # type: ignore[attr-defined]

    def observe_activation(pending: object) -> None:
        nonlocal activation_calls
        activation_calls += 1
        assert preview.state.playback_status is PlaybackStatus.CLOSED
        assert cancel_calls == {"audio": 1, "video": 1}
        assert close_calls == expected_close_calls
        original_commit(pending)

    monkeypatch.setattr(session, "_commit_document_switch", observe_activation)

    with pytest.raises(DocumentSessionError) as raised:
        session.new_project(
            NewProjectRequest(target, "Preview retry", replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state.status is DocumentStatus.OPENING
    assert session.state.session_id == old_session_id
    assert session.state.path == old_path
    assert session.current_project is old_project
    assert session.timeline_edit_session is old_editing
    assert preview.state.playback_status is not PlaybackStatus.CLOSED
    assert storage.publish_calls == 1
    assert target in storage.paths
    assert cancel_calls == {"audio": 1, "video": 1}
    assert activation_calls == 0
    if failing_resource == "audio_decoder":
        assert close_calls == {
            "audio_decoder": 1,
            "video_decoder": 0,
            "audio_device": 0,
        }
    else:
        assert close_calls == {
            "audio_decoder": 1,
            "video_decoder": 1,
            "audio_device": 1,
        }

    ready = session.continue_document_switch()

    assert ready.status is DocumentStatus.READY
    assert ready.path == target
    assert ready.session_id != old_session_id
    assert storage.publish_calls == 1
    assert target in storage.paths
    assert preview.state.playback_status is PlaybackStatus.CLOSED
    assert cancel_calls == {"audio": 1, "video": 1}
    assert close_calls == expected_close_calls
    assert activation_calls == 1
    state_after_switch = session.state
    for result in (
        old_editing.move("clip-video-left", new_start=Time.seconds(1)),
        old_editing.undo(),
        old_editing.redo(),
    ):
        assert not result.accepted
        assert isinstance(result.error, EditingError)
        assert result.error.code == DocumentSessionErrorCode.OPERATION_STALE.value
        assert session.state == state_after_switch
    assert old_project.to_dict() == old_project_before
    closed_preview = preview.state
    calls_after_close = (cancel_calls.copy(), close_calls.copy())
    assert preview.close() is closed_preview
    assert (cancel_calls, close_calls) == calls_after_close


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
            lambda: session.exit_application(ExitApplicationRequest()),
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

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    assert raised.value.code is DocumentSessionErrorCode(code.value)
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

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project()

    assert raised.value.code is DocumentSessionErrorCode.VERIFY_FAILED
    assert isinstance(raised.value.__cause__, ProjectStorageError)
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


# ---------------------------------------------------------------------------
# Save As publication (Batch B2b)
# ---------------------------------------------------------------------------


def test_save_as_without_active_document_is_structured_and_has_no_io(
    tmp_path: Path,
) -> None:
    storage = FakeProjectStorage()
    session = DocumentSession(storage=storage)
    target = tmp_path / "absolute.movix"
    before = session.state

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project_as(SaveAsProjectRequest(target, replace_existing=False))

    assert raised.value.code is DocumentSessionErrorCode.NO_ACTIVE_PROJECT
    assert session.state == before
    assert storage.effects == ()


def test_save_as_during_opening_is_rejected_before_publication(
    tmp_path: Path,
) -> None:
    source = tmp_path / "project.movix"
    target = tmp_path / "target.movix"

    class _SaveAsDuringLoadStorage(FakeProjectStorage):
        def __init__(self, files: dict[Path, bytes]) -> None:
            super().__init__(files)
            self.session: DocumentSession | None = None
            self.reentrant_error: DocumentSessionError | None = None

        def load_candidate(self, request: ProjectLoadRequest):
            assert self.session is not None
            try:
                self.session.save_project_as(
                    SaveAsProjectRequest(target, replace_existing=False)
                )
            except DocumentSessionError as error:
                self.reentrant_error = error
            return super().load_candidate(request)

    storage = _SaveAsDuringLoadStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    storage.session = session

    state = session.open_project(OpenProjectRequest(source))

    assert state.status is DocumentStatus.READY
    assert storage.reentrant_error is not None
    assert (
        storage.reentrant_error.code
        is DocumentSessionErrorCode.OPERATION_ACTIVE
    )
    assert target not in storage.paths


def test_save_as_during_saving_is_rejected_before_publication(
    tmp_path: Path,
) -> None:
    path = tmp_path / "saving.movix"
    target = tmp_path / "save-as-target.movix"
    storage = _ReentrantSaveStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    storage.session = session
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state

    captured: list[DocumentSessionError | None] = []

    def attempt_save_as_during_save(_request: ProjectPublishRequest) -> None:
        try:
            session.save_project_as(
                SaveAsProjectRequest(target, replace_existing=False)
            )
        except DocumentSessionError as error:
            captured.append(error)
        else:
            captured.append(None)

    storage.on_publish = attempt_save_as_during_save

    saved = session.save_project()

    assert saved.status is DocumentStatus.READY
    assert len(captured) == 1
    assert captured[0] is not None
    assert captured[0].code is DocumentSessionErrorCode.SAVING
    assert not saved.is_dirty
    assert target not in storage.paths


def test_clean_canonical_save_as_switches_path_source_schema_and_baseline(
    tmp_path: Path,
) -> None:
    source = tmp_path / "clean-canonical.movix"
    target = tmp_path / "target-clean-canonical.movix"
    storage = FakeProjectStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    before = session.state
    editing = session.timeline_edit_session
    assert editing is not None
    frozen = create_project_snapshot(session.current_project)

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert saved.status is DocumentStatus.READY
    assert saved.path == target
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    assert saved.observed_schema == PROJECT_JSON_SCHEMA
    assert saved.session_id == before.session_id
    assert saved.project_revision == before.project_revision
    assert saved.state_revision == before.state_revision + 2
    assert not saved.is_dirty
    assert saved.last_error is None
    assert editing.history.saved_cursor == editing.history.cursor == 0
    published = storage.read_file(target)
    assert create_project_snapshot(Project.from_dict(json.loads(published))).matches(
        frozen
    )


def test_dirty_canonical_save_as_switches_path_source_schema_and_baseline(
    tmp_path: Path,
) -> None:
    source = tmp_path / "dirty-canonical.movix"
    target = tmp_path / "target-dirty-canonical.movix"
    storage = FakeProjectStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    frozen = create_project_snapshot(session.current_project)
    source_bytes = storage.read_file(source)

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert saved.status is DocumentStatus.READY
    assert saved.path == target
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    assert saved.observed_schema == PROJECT_JSON_SCHEMA
    assert saved.session_id == before.session_id
    assert saved.project_revision == before.project_revision
    assert saved.state_revision == before.state_revision + 2
    assert not saved.is_dirty
    assert editing.history.saved_cursor == editing.history.cursor == 1
    published = storage.read_file(target)
    assert create_project_snapshot(Project.from_dict(json.loads(published))).matches(
        frozen
    )
    assert storage.read_file(source) == source_bytes


def test_clean_legacy_save_as_switches_to_canonical(tmp_path: Path) -> None:
    source = tmp_path / "clean-legacy.movix.json"
    target = tmp_path / "target-from-legacy.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({source: source_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    before = session.state
    assert before.source_kind is DocumentSourceKind.LEGACY

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert saved.path == target
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    assert saved.observed_schema == PROJECT_JSON_SCHEMA
    assert not saved.is_dirty
    assert saved.session_id == before.session_id
    assert storage.read_file(source) == source_bytes


def test_dirty_legacy_save_as_switches_to_canonical(tmp_path: Path) -> None:
    source = tmp_path / "dirty-legacy.movix.json"
    target = tmp_path / "target-from-dirty-legacy.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({source: source_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    assert before.source_kind is DocumentSourceKind.LEGACY
    assert before.is_dirty

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert saved.path == target
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    assert saved.observed_schema == PROJECT_JSON_SCHEMA
    assert not saved.is_dirty
    assert saved.session_id == before.session_id
    assert editing.history.saved_cursor == editing.history.cursor == 1
    assert storage.read_file(source) == source_bytes


def test_recovered_save_as_switches_to_canonical(tmp_path: Path) -> None:
    source = tmp_path / "recovered.movix"
    target = tmp_path / "target-from-recovered.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({source: source_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    active = session._active  # type: ignore[attr-defined]
    assert active is not None
    session._active = replace(  # type: ignore[attr-defined]
        active, source_kind=DocumentSourceKind.RECOVERED
    )
    before = session.state
    assert before.source_kind is DocumentSourceKind.RECOVERED

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert saved.path == target
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    assert saved.observed_schema == PROJECT_JSON_SCHEMA
    assert not saved.is_dirty
    assert saved.session_id == before.session_id


def test_dirty_recovered_save_as_switches_to_canonical(tmp_path: Path) -> None:
    source = tmp_path / "dirty-recovered.movix"
    target = tmp_path / "target-from-dirty-recovered.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({source: source_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    active = session._active  # type: ignore[attr-defined]
    assert active is not None
    session._active = replace(  # type: ignore[attr-defined]
        active, source_kind=DocumentSourceKind.RECOVERED
    )
    before = session.state
    assert before.source_kind is DocumentSourceKind.RECOVERED
    assert before.is_dirty

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert saved.path == target
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    assert not saved.is_dirty
    assert editing.history.saved_cursor == editing.history.cursor == 1


@pytest.mark.parametrize(
    ("raw_name", "expected_name"),
    [
        ("project", "project.movix"),
        ("project.MOVIX", "project.movix"),
        ("project.json", "project.movix"),
        ("project.movix.json", "project.movix"),
        ("project.MOVIX.JSON", "project.movix"),
        ("project.movix", "project.movix"),
        ("project.txt", "project.movix"),
        ("already.lower.movix", "already.lower.movix"),
    ],
)
def test_save_as_normalizes_target_extension_to_lowercase_movix(
    tmp_path: Path,
    raw_name: str,
    expected_name: str,
) -> None:
    source = tmp_path / "source.movix"
    raw_target = tmp_path / raw_name
    expected_target = tmp_path / expected_name
    storage = FakeProjectStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))

    saved = session.save_project_as(
        SaveAsProjectRequest(raw_target, replace_existing=False)
    )

    assert saved.path == expected_target
    assert expected_target in storage.paths


def test_save_as_rejects_relative_path_at_request_construction() -> None:
    with pytest.raises(ValueError, match="must be absolute"):
        SaveAsProjectRequest(Path("relative.movix"), replace_existing=False)


@pytest.mark.parametrize(
    ("raw_name", "expected_name"),
    [
        ("project", "project.movix"),
        ("project.MOVIX", "project.movix"),
        ("project.json", "project.movix"),
        ("project.movix.json", "project.movix"),
        ("project.MOVIX.JSON", "project.movix"),
        ("project.movix", "project.movix"),
        ("project.txt", "project.movix"),
        ("already.lower.movix", "already.lower.movix"),
    ],
)
def test_save_as_request_target_is_filename_normalized_at_construction(
    tmp_path: Path,
    raw_name: str,
    expected_name: str,
) -> None:
    request = SaveAsProjectRequest(
        tmp_path / raw_name, replace_existing=False
    )

    assert request.target.name == expected_name
    assert request.target.parent == tmp_path
    assert request.target.is_absolute()


def test_save_as_request_target_preserves_parent_directory(tmp_path: Path) -> None:
    nested = tmp_path / "nested" / "dir"
    nested.mkdir(parents=True)

    request = SaveAsProjectRequest(
        nested / "movie.json", replace_existing=True
    )

    assert request.target == nested / "movie.movix"
    assert request.replace_existing is True


def test_save_as_request_rejects_non_bool_replace_existing(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="replace_existing must be bool"):
        SaveAsProjectRequest(tmp_path / "target.movix", replace_existing="true")  # type: ignore[arg-type]


@pytest.mark.parametrize("replace_existing", [False, True])
def test_save_as_replace_intent_is_passed_to_storage(
    tmp_path: Path,
    replace_existing: bool,
) -> None:
    source = tmp_path / "source.movix"
    target = tmp_path / "target.movix"
    storage = _ObservingStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    storage.session = session
    session.open_project(OpenProjectRequest(source))
    if replace_existing:
        target.write_text("pre-existing")

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=replace_existing)
    )

    assert saved.status is DocumentStatus.READY
    published = storage.published_requests[-1]
    assert published.replace_existing is replace_existing
    assert published.target == target


def test_save_as_no_clobber_rejects_existing_target_without_io(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.movix"
    target = tmp_path / "existing.movix"
    existing_bytes = b"do-not-overwrite"
    storage = FakeProjectStorage(
        {
            source: _project_bytes(make_linked_av_scenario().project),
            target: existing_bytes,
        }
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    before = session.state

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project_as(
            SaveAsProjectRequest(target, replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.TARGET_EXISTS
    assert storage.read_file(target) == existing_bytes
    assert session.state.path == before.path
    assert session.state.source_kind is before.source_kind
    assert session.state.is_dirty is False


def test_save_as_replace_existing_overwrites_target(tmp_path: Path) -> None:
    source = tmp_path / "source.movix"
    target = tmp_path / "overwrite.movix"
    existing_bytes = b"old-content"
    storage = FakeProjectStorage(
        {
            source: _project_bytes(make_linked_av_scenario().project),
            target: existing_bytes,
        }
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=True)
    )

    assert saved.status is DocumentStatus.READY
    assert saved.path == target
    assert storage.read_file(target) != existing_bytes


def test_standard_storage_save_as_publishes_canonical_movix_file(
    tmp_path: Path,
) -> None:
    source = tmp_path / "standard-source.movix"
    target = tmp_path / "standard-target.movix"
    source.write_bytes(_project_bytes(make_linked_av_scenario().project))
    session = DocumentSession(storage=StandardLibraryProjectStorage())
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(2)).accepted

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert not saved.is_dirty
    assert saved.path == target
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    restored = Project.load_json(target)
    assert restored.get_timeline("timeline-1").get_item(
        "clip-video-left"
    ).timeline_range.start == Time.seconds(2)
    source_bytes = source.read_bytes()
    restored_source = Project.load_json(source)
    assert restored_source.get_timeline("timeline-1").get_item(
        "clip-video-left"
    ).timeline_range.start == Time.seconds(0)


def test_save_as_success_preserves_session_project_revision_and_history_identity(
    tmp_path: Path,
) -> None:
    source = tmp_path / "identity.movix"
    target = tmp_path / "identity-target.movix"
    storage = FakeProjectStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=_IdentityFactory("open", "save-as"),
        session_id_factory=_IdentityFactory("stable-session"),
    )
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    before_history_entries = editing.history.entries
    before_history_object = editing.history

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert saved.session_id == before.session_id == "stable-session"
    assert saved.project_revision == before.project_revision
    assert saved.project_id == before.project_id
    assert saved.timeline_id == before.timeline_id
    assert session.timeline_edit_session is editing
    assert editing.history is before_history_object
    assert editing.history.entries == before_history_entries
    assert editing.history.saved_cursor == editing.history.cursor == 1
    assert session.current_project is project


def test_save_as_observes_uncached_project_change_before_publication(
    tmp_path: Path,
) -> None:
    source = tmp_path / "uncached.movix"
    target = tmp_path / "uncached-target.movix"
    storage = FakeProjectStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    project = session.current_project
    assert project is not None
    clean = session.state
    session.guard_persistent_mutation()
    project.create_timeline(name="Uncached", edit_rate=FrameRate(30, 1))

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert not saved.is_dirty
    assert saved.project_revision == clean.project_revision + 1
    assert saved.path == target
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    published = storage.read_file(target)
    restored = Project.from_dict(json.loads(published))
    assert any(t.name == "Uncached" for t in restored.timelines)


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
def test_save_as_storage_failures_preserve_state_project_history_and_files(
    tmp_path: Path,
    phase: ProjectStoragePhase,
    code: ProjectStorageErrorCode,
) -> None:
    """Normal storage failure: publication never completed, so the target file
    is byte-for-byte unchanged. This is distinct from a port violation where
    storage completed publication then returned a forged receipt.
    """
    source = tmp_path / "failure-source.movix"
    target = tmp_path / "failure-target.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    target_bytes = b"pre-existing-target-bytes"
    storage = FakeProjectStorage(
        {
            source: source_bytes,
            target: target_bytes,
        }
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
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

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project_as(
            SaveAsProjectRequest(target, replace_existing=True)
        )

    assert raised.value.code is DocumentSessionErrorCode(code.value)
    assert _active_truth(session.state) == _active_truth(before)
    assert session.state.last_error is not None
    assert session.state.last_error.code == code.value
    assert project.to_dict() == before_project
    assert editing.history.entries == before_entries
    assert editing.history.cursor == before_cursor
    assert editing.history.saved_cursor == before_saved_cursor
    assert storage.read_file(source) == source_bytes
    assert storage.read_file(target) == target_bytes


@pytest.mark.parametrize("mismatch", ["operation", "hash", "replace", "target"])
def test_save_as_rejects_mismatched_receipt_without_advancing_baseline(
    tmp_path: Path,
    mismatch: str,
) -> None:
    """Port violation boundary: storage completed publication then returned a
    forged receipt. App must reject the receipt and not advance path/source/
    schema/baseline/history, but it cannot roll back the external target that
    the storage already published. This is distinct from a normal storage
    failure where publication never completed and the target file is unchanged.
    """
    source = tmp_path / f"mismatch-{mismatch}-source.movix"
    target = tmp_path / f"mismatch-{mismatch}-target.movix"

    def mutate(receipt: ProjectPublicationReceipt) -> ProjectPublicationReceipt:
        if mismatch == "operation":
            return replace(receipt, operation_id="stale-save-as-operation")
        if mismatch == "hash":
            return replace(receipt, published_sha256="0" * 64)
        if mismatch == "replace":
            return replace(receipt, replace_existing=not receipt.replace_existing)
        return replace(
            receipt,
            target=receipt.target.with_name("different-target.movix"),
        )

    storage = _ReceiptMutatingStorage(
        {source: _project_bytes(make_linked_av_scenario().project)},
        mutate,
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project_as(
            SaveAsProjectRequest(target, replace_existing=False)
        )

    if mismatch == "operation":
        assert isinstance(raised.value, DocumentSessionError)
        assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
    else:
        assert raised.value.code is DocumentSessionErrorCode.VERIFY_FAILED
        assert isinstance(raised.value.__cause__, ProjectStorageError)
    assert session.state.status is DocumentStatus.READY
    assert session.state.is_dirty
    assert session.state.path == source
    assert session.state.source_kind is DocumentSourceKind.CANONICAL
    assert editing.history.saved_cursor == 0
    # The fake storage completed publication before returning the forged
    # receipt. App rejects the receipt but cannot roll back the external
    # target; this is a storage port violation, not a normal failure.
    assert target in storage.paths


def test_save_as_rejects_stale_session_receipt_without_advancing_baseline(
    tmp_path: Path,
) -> None:
    """Port violation boundary: storage completed publication, then a stale
    session identity was injected before the receipt returned. App must reject
    the stale receipt and not advance path/source/schema/baseline/history, but
    it cannot roll back the external target that the storage already published.
    """
    source = tmp_path / "stale-session-source.movix"
    target = tmp_path / "stale-session-target.movix"
    storage = _StaleSessionReceiptStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(
        storage=storage,
        session_id_factory=_IdentityFactory("original-session"),
    )
    storage.session = session
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project_as(
            SaveAsProjectRequest(target, replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert session.state.status is DocumentStatus.READY
    assert session.state.session_id == "replacement-session"
    assert session.state.is_dirty
    assert session.state.path == source
    assert editing.history.saved_cursor == 0
    # The fake storage completed publication before the stale session was
    # injected. App rejects the receipt but cannot roll back the external
    # target; this is a storage port violation, not a normal failure.
    assert target in storage.paths


def test_save_as_does_not_resolve_paths_after_publish_returns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "post-publish-source.movix"
    target = tmp_path / "post-publish-target.movix"
    storage = _PostPublishResolveGuardStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    original_resolve = Path.resolve

    def guard_resolve(value: Path, strict: bool = False) -> Path:
        if storage.publish_returned:
            raise AssertionError("Path.resolve called after Save As publication")
        return original_resolve(value, strict=strict)

    monkeypatch.setattr(Path, "resolve", guard_resolve)

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )

    assert storage.publish_returned
    assert saved.status is DocumentStatus.READY
    assert not saved.is_dirty
    assert saved.path == target


def test_save_as_saving_rejects_mutations_and_document_reentry(
    tmp_path: Path,
) -> None:
    source = tmp_path / "saving-source.movix"
    new_target = tmp_path / "blocked-new.movix"
    save_as_target = tmp_path / "blocked-save-as.movix"
    storage = _ReentrantSaveStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory(
        "open-saving-as",
        "save-as-saving",
        "must-not-be-consumed",
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    storage.session = session
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    project = session.current_project
    assert editing is not None and project is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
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
                OpenProjectRequest(source, discard_dirty=True)
            ),
            session.save_project,
            lambda: session.save_project_as(
                SaveAsProjectRequest(save_as_target, replace_existing=False)
            ),
            lambda: session.exit_application(ExitApplicationRequest()),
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

    saved = session.save_project_as(
        SaveAsProjectRequest(
            tmp_path / "save-as-success.movix", replace_existing=False
        )
    )

    assert saved.status is DocumentStatus.READY
    assert not saved.is_dirty
    assert saved.source_kind is DocumentSourceKind.CANONICAL
    assert operation_ids.calls == 2


def test_save_as_target_normalization_failure_restores_ready_without_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "norm-fail-source.movix"
    target = tmp_path / "norm-fail-target.movix"
    storage = FakeProjectStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    before = session.state
    effects = storage.effects

    def fail_resolve(_path: Path, strict: bool = False) -> Path:
        del strict
        raise PermissionError("injected Save As target normalization failure")

    monkeypatch.setattr(Path, "resolve", fail_resolve)

    with pytest.raises(DocumentSessionError) as raised:
        session.save_project_as(
            SaveAsProjectRequest(target, replace_existing=False)
        )

    assert raised.value.code is DocumentSessionErrorCode.PERMISSION_DENIED
    assert raised.value.phase == "prepare"
    assert storage.effects == effects
    assert _active_truth(session.state) == _active_truth(before)
    assert session.state.last_error is not None
    assert (
        session.state.last_error.code
        == DocumentSessionErrorCode.PERMISSION_DENIED.value
    )


# ---------------------------------------------------------------------------
# Close Project state flow and dirty decision gate (Batch C1)
# ---------------------------------------------------------------------------


def test_close_without_active_document_is_structured_and_has_no_identity_or_io(
) -> None:
    storage = FakeProjectStorage()
    operation_ids = _IdentityFactory("must-not-be-consumed")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    before = session.state

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())

    assert raised.value.code is DocumentSessionErrorCode.NO_ACTIVE_PROJECT
    assert raised.value.operation_id is None
    assert session.state == before
    assert session.current_project is None
    assert session.timeline_edit_session is None
    assert operation_ids.calls == 0
    assert storage.effects == ()


def test_close_request_is_immutable_and_validates_discard_dirty_bool(
    tmp_path: Path,
) -> None:
    request = CloseProjectRequest()

    assert request.discard_dirty is False
    with pytest.raises(FrozenInstanceError):
        request.discard_dirty = True  # type: ignore[misc]
    with pytest.raises(TypeError, match="discard_dirty must be bool"):
        CloseProjectRequest(discard_dirty=1)  # type: ignore[arg-type]

    session = _open_linked_session(tmp_path)
    before = session.state
    with pytest.raises(TypeError, match="request must be a CloseProjectRequest"):
        session.close_project(object())  # type: ignore[arg-type]
    assert session.state == before


def test_clean_canonical_close_releases_active_truth_without_io_or_revision_reset(
    tmp_path: Path,
) -> None:
    path = tmp_path / "clean-close.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes})
    operation_ids = _IdentityFactory("open-clean-close", "close-clean")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
        session_id_factory=_IdentityFactory("clean-close-session"),
    )
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    editing = session.timeline_edit_session
    before = session.state
    effects = storage.effects
    assert project is not None and editing is not None
    before_project = project.to_dict()
    before_history = editing.history.entries

    closed = session.close_project(CloseProjectRequest())

    assert closed == DocumentState(
        status=DocumentStatus.NO_DOCUMENT,
        state_revision=before.state_revision + 2,
        session_id=None,
        operation_id=None,
        project_id=None,
        timeline_id=None,
        display_name=None,
        path=None,
        source_kind=None,
        observed_schema=None,
        project_revision=before.project_revision,
        is_dirty=False,
        last_error=None,
    )
    assert session.current_project is None
    assert session.timeline_edit_session is None
    assert session._active is None  # type: ignore[attr-defined]
    assert storage.effects == effects
    assert storage.read_file(path) == source_bytes
    assert project.to_dict() == before_project
    assert editing.history.entries == before_history
    assert operation_ids.calls == 2


def test_clean_legacy_close_does_not_rewrite_legacy_source(tmp_path: Path) -> None:
    path = tmp_path / "clean-close.movix.json"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes})
    session = DocumentSession(storage=storage)
    opened = session.open_project(OpenProjectRequest(path))
    effects = storage.effects
    assert opened.source_kind is DocumentSourceKind.LEGACY
    assert not opened.is_dirty

    closed = session.close_project(CloseProjectRequest())

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert storage.effects == effects
    assert storage.read_file(path) == source_bytes


def test_dirty_close_confirmation_preserves_identity_error_history_and_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "dirty-close.movix"
    bad_path = tmp_path / "bad.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes, bad_path: b"bad-json"})
    operation_ids = _IdentityFactory(
        "open-dirty-close",
        "open-bad",
        "must-not-be-consumed",
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    with pytest.raises(DocumentSessionError):
        session.open_project(OpenProjectRequest(bad_path))
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    effects = storage.effects
    history = (
        editing.history.entries,
        editing.history.cursor,
        editing.history.saved_cursor,
    )
    assert before.is_dirty and before.last_error is not None

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest(discard_dirty=False))

    assert (
        raised.value.code
        is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    )
    assert raised.value.operation_id is None
    assert session.state == before
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert (
        editing.history.entries,
        editing.history.cursor,
        editing.history.saved_cursor,
    ) == history
    assert storage.effects == effects
    assert storage.read_file(path) == source_bytes
    assert operation_ids.calls == 2


def test_close_observes_uncached_non_history_mutation_before_dirty_gate(
    tmp_path: Path,
) -> None:
    path = tmp_path / "uncached-close.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory("open-uncached", "must-not-be-consumed")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    before = session.state
    effects = storage.effects
    active_before = session._active  # type: ignore[attr-defined]
    assert active_before is not None
    baseline = active_before.saved_baseline
    project.create_timeline(name="Uncached", edit_rate=FrameRate(30, 1))
    assert session.state == before

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())

    assert (
        raised.value.code
        is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    )
    after = session.state
    assert after.status is DocumentStatus.READY
    assert after.operation_id is None
    assert after.is_dirty
    assert after.project_revision == before.project_revision + 1
    assert after.state_revision == before.state_revision + 1
    assert after.session_id == before.session_id
    assert after.project_id == before.project_id
    assert after.timeline_id == before.timeline_id
    assert after.display_name == before.display_name
    assert after.path == before.path
    assert after.source_kind is before.source_kind
    assert after.observed_schema == before.observed_schema
    assert after.last_error == before.last_error
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert editing.history.entries == ()
    assert editing.history.cursor == editing.history.saved_cursor == 0
    active_after = session._active  # type: ignore[attr-defined]
    assert active_after is not None
    assert active_after.saved_baseline is baseline
    assert active_after.current_snapshot.matches(create_project_snapshot(project))
    assert storage.effects == effects
    assert operation_ids.calls == 1


def test_close_rejects_invalid_core_project_before_identity_or_release(
    tmp_path: Path,
) -> None:
    path = tmp_path / "invalid-close.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory("open-invalid", "must-not-be-consumed")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    clip = project.get_timeline("timeline-1").get_item("clip-video-left")
    object.__setattr__(clip, "asset_id", "missing-asset")
    before = session.state
    effects = storage.effects

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest(discard_dirty=True))

    assert raised.value.code is DocumentSessionErrorCode.PROJECT_INVALID
    assert raised.value.operation_id is None
    assert session.state == before
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert storage.effects == effects
    assert operation_ids.calls == 1


def test_dirty_discard_close_keeps_source_project_and_history_byte_for_byte(
    tmp_path: Path,
) -> None:
    path = tmp_path / "discard-close.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    before = session.state
    project.create_timeline(name="Uncached discard", edit_rate=FrameRate(30, 1))
    assert session.state == before
    before_project = project.to_dict()
    before_history = editing.history.entries
    effects = storage.effects

    closed = session.close_project(CloseProjectRequest(discard_dirty=True))

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert closed.project_revision == before.project_revision + 1
    assert closed.state_revision == before.state_revision + 3
    assert storage.effects == effects
    assert storage.read_file(path) == source_bytes
    assert project.to_dict() == before_project
    assert editing.history.entries == before_history
    assert editing.history.cursor == 1
    assert editing.history.saved_cursor == 0


def test_dirty_canonical_save_success_then_second_close_continues(
    tmp_path: Path,
) -> None:
    path = tmp_path / "save-then-close.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())
    assert (
        raised.value.code
        is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    )

    saved = session.save_project()
    saved_bytes = storage.read_file(path)
    effects_after_save = storage.effects
    closed = session.close_project(CloseProjectRequest())

    assert saved.status is DocumentStatus.READY and not saved.is_dirty
    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert storage.effects == effects_after_save
    assert storage.read_file(path) == saved_bytes


def test_canonical_save_failure_keeps_ready_dirty_and_caller_does_not_close(
    tmp_path: Path,
) -> None:
    path = tmp_path / "save-failure-before-close.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    with pytest.raises(DocumentSessionError):
        session.close_project(CloseProjectRequest())
    storage.fail_next(
        ProjectStoragePhase.WRITE,
        code=ProjectStorageErrorCode.WRITE_FAILED,
    )

    with pytest.raises(DocumentSessionError):
        session.save_project()

    assert session.state.status is DocumentStatus.READY
    assert session.state.is_dirty
    assert session.current_project is not None
    assert session.timeline_edit_session is editing
    assert storage.read_file(path) == source_bytes


def test_dirty_legacy_save_as_success_then_second_close_keeps_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "legacy-save-close.movix.json"
    target = tmp_path / "legacy-save-close.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({source: source_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted

    with pytest.raises(DocumentSessionError) as close_required:
        session.close_project(CloseProjectRequest())
    assert (
        close_required.value.code
        is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    )
    with pytest.raises(DocumentSessionError) as save_as_required:
        session.save_project()
    assert (
        save_as_required.value.code
        is DocumentSessionErrorCode.SAVE_AS_REQUIRED
    )

    saved = session.save_project_as(
        SaveAsProjectRequest(target, replace_existing=False)
    )
    target_bytes = storage.read_file(target)
    effects_after_save_as = storage.effects
    closed = session.close_project(CloseProjectRequest())

    assert saved.source_kind is DocumentSourceKind.CANONICAL
    assert saved.path == target and not saved.is_dirty
    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert storage.read_file(source) == source_bytes
    assert storage.read_file(target) == target_bytes
    assert storage.effects == effects_after_save_as


def test_legacy_save_as_failure_or_caller_cancel_does_not_close(
    tmp_path: Path,
) -> None:
    source = tmp_path / "legacy-save-as-failure.movix.json"
    target = tmp_path / "legacy-save-as-failure.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({source: source_bytes})
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    with pytest.raises(DocumentSessionError):
        session.close_project(CloseProjectRequest())
    with pytest.raises(DocumentSessionError) as save_as_required:
        session.save_project()
    assert (
        save_as_required.value.code
        is DocumentSessionErrorCode.SAVE_AS_REQUIRED
    )
    storage.fail_next(
        ProjectStoragePhase.WRITE,
        code=ProjectStorageErrorCode.WRITE_FAILED,
    )

    with pytest.raises(DocumentSessionError):
        session.save_project_as(
            SaveAsProjectRequest(target, replace_existing=False)
        )

    after_failure = session.state
    assert after_failure.status is DocumentStatus.READY
    assert after_failure.is_dirty
    assert session.timeline_edit_session is editing
    assert storage.read_file(source) == source_bytes
    assert target not in storage.paths

    # Save As dialog Cancel and dirty dialog Cancel are caller decisions:
    # neither calls DocumentSession again.
    cancelled = session.state
    assert cancelled == after_failure
    assert session.current_project is not None


def test_closing_retains_active_until_commit_then_releases_all_owned_references(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    active = session._active  # type: ignore[attr-defined]
    assert project is not None and editing is not None and active is not None
    before = session.state
    observed: list[DocumentState] = []
    original_commit = session._commit_close  # type: ignore[attr-defined]

    def observe_commit(prepared: object) -> None:
        closing = session.state
        observed.append(closing)
        assert closing.status is DocumentStatus.CLOSING
        assert closing.session_id == before.session_id
        assert closing.operation_id is not None
        assert closing.project_id == before.project_id
        assert closing.path == before.path
        assert session.current_project is project
        assert session.timeline_edit_session is editing
        assert session._active is active  # type: ignore[attr-defined]
        original_commit(prepared)

    monkeypatch.setattr(session, "_commit_close", observe_commit)

    closed = session.close_project(CloseProjectRequest())

    assert len(observed) == 1
    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert closed.session_id is None and closed.operation_id is None
    assert session.current_project is None
    assert session.timeline_edit_session is None
    assert session._active is None  # type: ignore[attr-defined]
    assert closed.project_revision == before.project_revision
    assert closed.state_revision == before.state_revision + 2


def test_closing_rejects_edits_document_reentry_and_persistent_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "closing-gates.movix"
    new_target = tmp_path / "closing-new.movix"
    save_as_target = tmp_path / "closing-save-as.movix"
    storage = FakeProjectStorage(
        {source: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory(
        "open-closing-gates",
        "close-gates",
        "must-not-be-consumed",
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(source))
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    original_commit = session._commit_close  # type: ignore[attr-defined]

    def verify_closing_gates(prepared: object) -> None:
        before_state = session.state
        before_project = project.to_dict()
        before_entries = editing.history.entries
        before_cursor = editing.history.cursor
        before_saved_cursor = editing.history.saved_cursor
        before_effects = storage.effects
        for result in (
            editing.move("clip-video-left", new_start=Time.seconds(1)),
            editing.undo(),
            editing.redo(),
        ):
            assert not result.accepted
            assert isinstance(result.error, EditingError)
            assert result.error.code == DocumentSessionErrorCode.OPERATION_ACTIVE.value
            assert session.state == before_state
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
                OpenProjectRequest(source, discard_dirty=True)
            ),
            session.save_project,
            lambda: session.save_project_as(
                SaveAsProjectRequest(save_as_target, replace_existing=False)
            ),
            lambda: session.close_project(
                CloseProjectRequest(discard_dirty=True)
            ),
            lambda: session.attach_child_coordinators(
                session_id=before_state.session_id or "",
                preview=_LifecyclePreview([]),
            ),
            session.guard_persistent_mutation,
            session.refresh_project_state,
        ):
            with pytest.raises(DocumentSessionError) as raised:
                operation()
            assert raised.value.code is DocumentSessionErrorCode.OPERATION_ACTIVE
            assert session.state == before_state
        assert project.to_dict() == before_project
        assert editing.history.entries == before_entries
        assert editing.history.cursor == before_cursor
        assert editing.history.saved_cursor == before_saved_cursor
        assert storage.effects == before_effects
        original_commit(prepared)

    monkeypatch.setattr(session, "_commit_close", verify_closing_gates)

    closed = session.close_project(CloseProjectRequest())

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert operation_ids.calls == 2
    assert save_as_target not in storage.paths
    assert new_target not in storage.paths


def test_old_editing_session_is_stale_after_close_and_cannot_mutate_old_project(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    assert editing.move("clip-video-left", new_start=Time.seconds(2)).accepted
    assert editing.undo().accepted
    before_project = project.to_dict()
    before_entries = editing.history.entries
    before_cursor = editing.history.cursor

    session.close_project(CloseProjectRequest(discard_dirty=True))
    closed = session.state
    for result in (
        editing.move("clip-video-left", new_start=Time.seconds(3)),
        editing.undo(),
        editing.redo(),
    ):
        assert not result.accepted
        assert isinstance(result.error, EditingError)
        assert result.error.code == DocumentSessionErrorCode.OPERATION_STALE.value
        assert session.state == closed
    assert project.to_dict() == before_project
    assert editing.history.entries == before_entries
    assert editing.history.cursor == before_cursor


def test_close_success_clears_existing_last_error(tmp_path: Path) -> None:
    source = tmp_path / "close-clears-error.movix"
    bad_path = tmp_path / "bad.movix"
    storage = FakeProjectStorage(
        {
            source: _project_bytes(make_linked_av_scenario().project),
            bad_path: b"bad-json",
        }
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(source))
    with pytest.raises(DocumentSessionError):
        session.open_project(OpenProjectRequest(bad_path))
    before = session.state
    assert before.status is DocumentStatus.READY
    assert not before.is_dirty and before.last_error is not None

    closed = session.close_project(CloseProjectRequest())

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert closed.last_error is None


@pytest.mark.parametrize(
    "close_identity",
    ["", "open-and-duplicate"],
)
def test_invalid_or_duplicate_close_operation_identity_is_atomic(
    tmp_path: Path,
    close_identity: str,
) -> None:
    path = tmp_path / f"identity-{close_identity or 'invalid'}.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory("open-and-duplicate", close_identity)
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    editing = session.timeline_edit_session
    before = session.state
    effects = storage.effects
    assert project is not None and editing is not None

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert raised.value.phase == "prepare_close"
    assert raised.value.operation_id is None
    assert session.state == before
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert storage.effects == effects
    assert operation_ids.calls == 2


def test_close_then_open_uses_new_session_and_old_editing_cannot_cross_session(
    tmp_path: Path,
) -> None:
    first = tmp_path / "close-first.movix"
    second = tmp_path / "close-second.movix"
    storage = FakeProjectStorage(
        {
            first: _project_bytes(make_linked_av_scenario().project),
            second: _project_bytes(_project_with_identity("second-project")),
        }
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=_IdentityFactory(
            "open-first",
            "close-first",
            "open-second",
        ),
        session_id_factory=_IdentityFactory("first-session", "second-session"),
    )
    first_state = session.open_project(OpenProjectRequest(first))
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    assert old_project is not None and old_editing is not None

    session.close_project(CloseProjectRequest())
    second_state = session.open_project(OpenProjectRequest(second))
    new_project = session.current_project
    before_stale_attempt = session.state
    old_project_before = old_project.to_dict()
    assert new_project is not None

    stale = old_editing.move("clip-video-left", new_start=Time.seconds(1))

    assert first_state.session_id == "first-session"
    assert second_state.session_id == "second-session"
    assert second_state.session_id != first_state.session_id
    assert second_state.project_id == "second-project"
    assert not stale.accepted
    assert isinstance(stale.error, EditingError)
    assert stale.error.code == DocumentSessionErrorCode.OPERATION_STALE.value
    assert session.state == before_stale_attempt
    assert session.current_project is new_project
    assert old_project.to_dict() == old_project_before


# ---------------------------------------------------------------------------
# Close Project child coordinator lifecycle (Batch C2a)
# ---------------------------------------------------------------------------


def test_child_lifecycle_protocols_are_public_and_attach_only_changes_state_revision(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    before = session.state
    events: list[str] = []
    export = _LifecycleExport(events)
    preview = _LifecyclePreview(events)

    attached = session.attach_child_coordinators(
        session_id=before.session_id or "",
        export=export,
        preview=preview,
    )

    assert DocumentExportLifecyclePort.__name__ == "DocumentExportLifecyclePort"
    assert DocumentPreviewLifecyclePort.__name__ == "DocumentPreviewLifecyclePort"
    assert callable(DocumentExportLifecyclePort.cancel)
    assert attached.state_revision == before.state_revision + 1
    assert attached.project_revision == before.project_revision
    assert attached.is_dirty == before.is_dirty
    assert attached.last_error == before.last_error
    assert export.active_queries == 0
    assert events == []


def test_child_attach_stale_empty_and_duplicate_registration_is_atomic(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    current_session_id = session.state.session_id
    assert current_session_id is not None
    events: list[str] = []
    export = _LifecycleExport(events)
    session.attach_child_coordinators(
        session_id=current_session_id,
        export=export,
    )
    before = session.state
    replacement_export = _LifecycleExport(events)
    candidate_preview = _LifecyclePreview(events)

    with pytest.raises(DocumentSessionError) as empty:
        session.attach_child_coordinators(session_id=current_session_id)
    with pytest.raises(DocumentSessionError) as stale:
        session.attach_child_coordinators(
            session_id="stale-session",
            preview=candidate_preview,
        )
    with pytest.raises(DocumentSessionError) as duplicate:
        session.attach_child_coordinators(
            session_id=current_session_id,
            export=replacement_export,
            preview=candidate_preview,
        )

    assert empty.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert stale.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert duplicate.value.code is DocumentSessionErrorCode.OPERATION_FAILED
    assert session.state == before
    assert session._export_child is export  # type: ignore[attr-defined]
    assert session._preview_child is None  # type: ignore[attr-defined]
    assert export.active_queries == 0
    assert replacement_export.active_queries == 0
    assert events == []


def test_child_attach_without_active_document_is_structured_and_atomic() -> None:
    session = DocumentSession(storage=FakeProjectStorage())
    before = session.state
    preview = _LifecyclePreview([])

    with pytest.raises(DocumentSessionError) as raised:
        session.attach_child_coordinators(
            session_id="missing-session",
            preview=preview,
        )

    assert raised.value.code is DocumentSessionErrorCode.NO_ACTIVE_PROJECT
    assert session.state == before
    assert preview.close_calls == 0


def test_active_export_gate_precedes_snapshot_dirty_identity_children_and_io(
    tmp_path: Path,
) -> None:
    path = tmp_path / "active-export.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory("open-active-export", "must-not-consume")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    events: list[str] = []
    export = _LifecycleExport(events, active=True)
    preview = _LifecyclePreview(events)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    project = session.current_project
    active_before = session._active  # type: ignore[attr-defined]
    assert project is not None and active_before is not None
    project.create_timeline(name="Unobserved", edit_rate=FrameRate(30, 1))
    before = session.state
    effects = storage.effects

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest(discard_dirty=True))

    assert raised.value.code is DocumentSessionErrorCode.EXPORT_ACTIVE
    assert session.state == before
    assert session._active is active_before  # type: ignore[attr-defined]
    assert operation_ids.calls == 1
    assert storage.effects == effects
    assert export.active_queries == 1
    assert export.cancel_calls == 0
    assert export.close_calls == preview.close_calls == 0
    assert events == []


def test_dirty_close_without_discard_does_not_close_children(tmp_path: Path) -> None:
    session = _open_linked_session(tmp_path)
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    events: list[str] = []
    export = _LifecycleExport(events)
    preview = _LifecyclePreview(events)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    before = session.state

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())

    assert raised.value.code is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    assert session.state == before
    assert export.active_queries == 1
    assert export.close_calls == preview.close_calls == 0
    assert events == []


@pytest.mark.parametrize("discard_dirty", [False, True])
def test_close_order_is_export_preview_then_editing_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    discard_dirty: bool,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    if discard_dirty:
        assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    events: list[str] = []

    def observe_child_close() -> None:
        assert session.state.status is DocumentStatus.CLOSING
        assert session.current_project is project
        assert session.timeline_edit_session is editing

    export = _LifecycleExport(events, on_close=observe_child_close)
    preview = _LifecyclePreview(events, on_close=observe_child_close)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    original_commit = session._commit_close  # type: ignore[attr-defined]

    def observe_release(pending: object) -> None:
        events.append("editing")
        assert session.current_project is project
        assert session.timeline_edit_session is editing
        original_commit(pending)

    monkeypatch.setattr(session, "_commit_close", observe_release)

    closed = session.close_project(
        CloseProjectRequest(discard_dirty=discard_dirty)
    )

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert events == ["export", "preview", "editing"]
    assert export.close_calls == preview.close_calls == 1
    assert session.current_project is None
    assert session.timeline_edit_session is None


def test_export_close_failure_stays_closing_and_retry_finishes_remaining_steps(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    project_before = project.to_dict()
    history_before = editing.history.entries
    events: list[str] = []
    export = _LifecycleExport(events, close_failures=1)
    preview = _LifecyclePreview(events)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())

    pending = session.state
    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert pending.status is DocumentStatus.CLOSING
    assert pending.last_error is not None
    assert pending.last_error.code == "document_child_close_pending"
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert project.to_dict() == project_before
    assert editing.history.entries == history_before
    assert events == ["export"]
    assert preview.close_calls == 0

    closed = session.continue_close_project()

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert closed.last_error is None
    assert events == ["export", "export", "preview"]
    assert export.close_calls == 2
    assert preview.close_calls == 1


def test_preview_close_failure_retries_preview_without_reclosing_export(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    events: list[str] = []
    export = _LifecycleExport(events)
    preview = _LifecyclePreview(events, close_failures=1)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())

    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state.status is DocumentStatus.CLOSING
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert events == ["export", "preview"]
    assert export.close_calls == 1

    closed = session.continue_close_project()

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert events == ["export", "preview", "preview"]
    assert export.close_calls == 1
    assert preview.close_calls == 2


def test_export_becoming_active_after_initial_gate_stays_pending_without_close(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    events: list[str] = []
    export = _LifecycleExport(
        events,
        active_observations=[False, True, False],
    )
    preview = _LifecyclePreview(events)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())

    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state.status is DocumentStatus.CLOSING
    assert export.active_queries == 2
    assert export.close_calls == preview.close_calls == 0
    assert events == []

    closed = session.continue_close_project()

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert export.active_queries == 3
    assert events == ["export", "preview"]


def test_continue_close_requires_pending_current_closing_identity(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    before = session.state

    with pytest.raises(DocumentSessionError) as not_closing:
        session.continue_close_project()

    assert not_closing.value.code is DocumentSessionErrorCode.OPERATION_ACTIVE
    assert session.state == before

    session._status = DocumentStatus.CLOSING  # type: ignore[attr-defined]
    with pytest.raises(DocumentSessionError) as no_pending:
        session.continue_close_project()
    assert no_pending.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert session.current_project is not None


def test_close_success_clears_child_strong_refs_and_new_session_does_not_reuse(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    events: list[str] = []
    export = _LifecycleExport(events)
    preview = _LifecyclePreview(events)
    export_ref = weakref.ref(export)
    preview_ref = weakref.ref(preview)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    session.close_project(CloseProjectRequest())
    assert session._export_child is None  # type: ignore[attr-defined]
    assert session._preview_child is None  # type: ignore[attr-defined]
    assert session._pending_close is None  # type: ignore[attr-defined]
    del export
    del preview
    gc.collect()
    assert export_ref() is None
    assert preview_ref() is None

    opened = session.new_project(
        NewProjectRequest(
            tmp_path / "new-session.movix",
            "New session",
            replace_existing=False,
        )
    )
    session.close_project(CloseProjectRequest())
    assert opened.status is DocumentStatus.READY
    assert events == ["export", "preview"]


def test_stale_close_continuation_cannot_close_or_release_new_session(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    events: list[str] = []
    export = _LifecycleExport(events, close_failures=1)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=export)
    with pytest.raises(DocumentSessionError):
        session.close_project(CloseProjectRequest())
    stale_pending = session._pending_close  # type: ignore[attr-defined]
    assert stale_pending is not None
    session.continue_close_project()
    new_state = session.new_project(
        NewProjectRequest(
            tmp_path / "replacement.movix",
            "Replacement",
            replace_existing=False,
        )
    )
    new_project = session.current_project
    calls_before = export.close_calls
    session._pending_close = stale_pending  # type: ignore[attr-defined]
    session._operation_id = stale_pending.operation_id  # type: ignore[attr-defined]
    session._status = DocumentStatus.CLOSING  # type: ignore[attr-defined]

    with pytest.raises(DocumentSessionError) as raised:
        session.continue_close_project()

    assert raised.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert session.current_project is new_project
    assert session.state.project_id == new_state.project_id
    assert export.close_calls == calls_before


def test_real_av_preview_coordinator_is_closed_through_document_lifecycle(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    timeline_id = session.state.timeline_id
    session_id = session.state.session_id
    assert project is not None and timeline_id is not None and session_id is not None
    preview = AVPreviewCoordinator(
        project=project,
        timeline_id=timeline_id,
        clock=FakePlaybackClock(),
    )
    session.attach_child_coordinators(
        session_id=session_id,
        preview=preview,
    )

    closed = session.close_project(CloseProjectRequest())

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert preview.state.playback_status is PlaybackStatus.CLOSED


def test_real_av_preview_audio_close_failure_keeps_document_pending_until_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    timeline_id = session.state.timeline_id
    session_id = session.state.session_id
    assert (
        project is not None
        and editing is not None
        and timeline_id is not None
        and session_id is not None
    )
    audio_decoder = FakeAudioDecoder()
    video_decoder = FakeVideoDecoder()
    audio_device = FakeAudioDevice()
    preview = AVPreviewCoordinator(
        project=project,
        timeline_id=timeline_id,
        clock=FakePlaybackClock(),
        audio_device=audio_device,
        audio_decoder=audio_decoder,
        video_decoder=video_decoder,
    )
    close_calls = 0
    close_failures = 1
    original_close = audio_decoder.close

    def close_audio_decoder() -> None:
        nonlocal close_calls, close_failures
        close_calls += 1
        if close_failures:
            close_failures -= 1
            raise RuntimeError("injected audio decoder close failure")
        original_close()

    monkeypatch.setattr(audio_decoder, "close", close_audio_decoder)
    session.attach_child_coordinators(
        session_id=session_id,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.close_project(CloseProjectRequest())

    pending = session.state
    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert pending.status is DocumentStatus.CLOSING
    assert pending.last_error is not None
    assert pending.last_error.code == "document_child_close_pending"
    assert preview.state.playback_status is not PlaybackStatus.CLOSED
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert close_calls == 1

    closed = session.continue_close_project()

    assert closed.status is DocumentStatus.NO_DOCUMENT
    assert closed.last_error is None
    assert preview.state.playback_status is PlaybackStatus.CLOSED
    assert session.current_project is None
    assert session.timeline_edit_session is None
    assert close_calls == 2


# ---------------------------------------------------------------------------
# Application Exit / CLOSED lifecycle (Batch C2b)
# ---------------------------------------------------------------------------


def test_exit_request_and_action_are_immutable_and_validate_types(
    tmp_path: Path,
) -> None:
    request = ExitApplicationRequest()

    assert request.discard_dirty is False
    assert request.active_export_action is None
    assert ExitExportAction.WAIT.value == "wait"
    assert ExitExportAction.CANCEL.value == "cancel"
    with pytest.raises(FrozenInstanceError):
        request.discard_dirty = True  # type: ignore[misc]
    with pytest.raises(TypeError, match="discard_dirty must be bool"):
        ExitApplicationRequest(discard_dirty=1)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="active_export_action"):
        ExitApplicationRequest(active_export_action="wait")  # type: ignore[arg-type]

    session = _open_linked_session(tmp_path)
    before = session.state
    with pytest.raises(TypeError, match="ExitApplicationRequest"):
        session.exit_application(object())  # type: ignore[arg-type]
    assert session.state == before


def test_no_document_exit_commits_closed_once_without_identity_or_io() -> None:
    storage = FakeProjectStorage()
    operation_ids = _IdentityFactory("must-not-be-consumed")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )

    closed = session.exit_application(
        ExitApplicationRequest(
            discard_dirty=True,
            active_export_action=ExitExportAction.CANCEL,
        )
    )

    assert closed == DocumentState(
        status=DocumentStatus.CLOSED,
        state_revision=1,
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
    assert operation_ids.calls == 0
    assert storage.effects == ()


def test_clean_ready_exit_without_children_releases_to_closed(tmp_path: Path) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    before = session.state
    assert project is not None and editing is not None

    closed = session.exit_application(ExitApplicationRequest())

    assert closed.status is DocumentStatus.CLOSED
    assert closed.state_revision == before.state_revision + 2
    assert closed.project_revision == before.project_revision
    assert closed.session_id is None and closed.operation_id is None
    assert closed.project_id is None and closed.path is None
    assert closed.last_error is None
    assert session.current_project is None
    assert session.timeline_edit_session is None


def test_terminal_children_exit_in_export_preview_release_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    events: list[str] = []
    export = _LifecycleExport(events)
    preview = _LifecyclePreview(events)
    assert project is not None and editing is not None
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    original_commit = session._commit_close  # type: ignore[attr-defined]

    def observe_release(pending: object) -> None:
        events.append("editing")
        assert session.current_project is project
        assert session.timeline_edit_session is editing
        original_commit(pending)

    monkeypatch.setattr(session, "_commit_close", observe_release)

    closed = session.exit_application(ExitApplicationRequest())

    assert closed.status is DocumentStatus.CLOSED
    assert events == ["export", "preview", "editing"]
    assert export.cancel_calls == 0


def test_dirty_exit_accepts_unobserved_snapshot_before_confirmation_without_cancel(
    tmp_path: Path,
) -> None:
    path = tmp_path / "dirty-exit.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory("open-dirty-exit", "must-not-consume")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    assert project is not None
    export = _LifecycleExport([], active=True)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=export)
    before = session.state
    project.create_timeline(name="Unobserved Exit", edit_rate=FrameRate(30, 1))

    with pytest.raises(DocumentSessionError) as raised:
        session.exit_application(
            ExitApplicationRequest(
                active_export_action=ExitExportAction.CANCEL,
            )
        )

    assert raised.value.code is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    after = session.state
    assert after.status is DocumentStatus.READY
    assert after.operation_id is None and after.is_dirty
    assert after.project_revision == before.project_revision + 1
    assert after.state_revision == before.state_revision + 1
    assert export.cancel_calls == export.close_calls == 0
    assert operation_ids.calls == 1
    assert storage.effects[-1][0] == "open-dirty-exit"


def test_dirty_discard_exit_does_not_publish_and_commits_closed(tmp_path: Path) -> None:
    session = _open_linked_session(tmp_path)
    storage = session._storage  # type: ignore[attr-defined]
    editing = session.timeline_edit_session
    assert isinstance(storage, FakeProjectStorage) and editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    effects = storage.effects

    closed = session.exit_application(
        ExitApplicationRequest(discard_dirty=True)
    )

    assert closed.status is DocumentStatus.CLOSED
    assert storage.effects == effects


def test_active_export_without_action_leaves_every_document_value_unchanged(
    tmp_path: Path,
) -> None:
    path = tmp_path / "active-exit.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    operation_ids = _IdentityFactory("open-active-exit", "must-not-consume")
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    export = _LifecycleExport([], active=True)
    session_id = session.state.session_id
    project = session.current_project
    active_before = session._active  # type: ignore[attr-defined]
    assert session_id is not None and project is not None
    session.attach_child_coordinators(session_id=session_id, export=export)
    project.create_timeline(name="Must stay unobserved", edit_rate=FrameRate(30, 1))
    before = session.state
    effects = storage.effects

    with pytest.raises(DocumentSessionError) as raised:
        session.exit_application(ExitApplicationRequest(discard_dirty=True))

    assert (
        raised.value.code
        is DocumentSessionErrorCode.EXPORT_EXIT_CONFIRMATION_REQUIRED
    )
    assert session.state == before
    assert session._active is active_before  # type: ignore[attr-defined]
    assert storage.effects == effects
    assert operation_ids.calls == 1
    assert export.active_queries == 1
    assert export.cancel_calls == export.close_calls == 0


def test_wait_is_non_blocking_and_closes_children_only_after_terminal(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    events: list[str] = []
    export = _LifecycleExport(events, active=True)
    preview = _LifecyclePreview(events)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    waiting = session.exit_application(
        ExitApplicationRequest(active_export_action=ExitExportAction.WAIT)
    )
    waiting_again = session.continue_exit_application()

    assert waiting.status is DocumentStatus.CLOSING
    assert waiting_again == waiting
    assert waiting.last_error is None
    assert export.active_queries == 3
    assert export.cancel_calls == export.close_calls == preview.close_calls == 0
    assert events == []

    export.active = False
    closed = session.continue_exit_application()

    assert closed.status is DocumentStatus.CLOSED
    assert events == ["export", "preview"]


def test_cancel_intent_is_sent_once_then_continuation_waits_for_terminal(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    events: list[str] = []
    export = _LifecycleExport(events, active=True)
    preview = _LifecyclePreview(events)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    waiting = session.exit_application(
        ExitApplicationRequest(active_export_action=ExitExportAction.CANCEL)
    )
    waiting_again = session.continue_exit_application()

    assert waiting.status is DocumentStatus.CLOSING
    assert waiting_again == waiting
    assert export.cancel_calls == 1
    assert export.close_calls == preview.close_calls == 0
    assert events == ["cancel"]

    export.active = False
    closed = session.continue_exit_application()

    assert closed.status is DocumentStatus.CLOSED
    assert export.cancel_calls == 1
    assert events == ["cancel", "export", "preview"]


def test_cancel_failure_keeps_project_and_retries_only_unaccepted_cancel(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    events: list[str] = []
    export = _LifecycleExport(events, active=True, cancel_failures=1)
    preview = _LifecyclePreview(events)
    assert project is not None and editing is not None
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.exit_application(
            ExitApplicationRequest(active_export_action=ExitExportAction.CANCEL)
        )

    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state.status is DocumentStatus.CLOSING
    assert session.current_project is project
    assert session.timeline_edit_session is editing
    assert export.cancel_calls == 1
    assert export.close_calls == preview.close_calls == 0

    waiting = session.continue_exit_application()
    waiting_again = session.continue_exit_application()

    assert waiting.status is DocumentStatus.CLOSING
    assert waiting_again == waiting
    assert export.cancel_calls == 2
    assert export.close_calls == preview.close_calls == 0

    export.active = False
    closed = session.continue_exit_application()
    assert closed.status is DocumentStatus.CLOSED
    assert export.cancel_calls == 2


@pytest.mark.parametrize(
    ("export_failures", "preview_failures", "expected_events"),
    [
        (1, 0, ["export", "export", "preview"]),
        (0, 1, ["export", "preview", "preview"]),
    ],
)
def test_exit_reuses_retry_safe_child_close_steps_after_export_terminal(
    tmp_path: Path,
    export_failures: int,
    preview_failures: int,
    expected_events: list[str],
) -> None:
    session = _open_linked_session(tmp_path)
    events: list[str] = []
    export = _LifecycleExport(events, close_failures=export_failures)
    preview = _LifecyclePreview(events, close_failures=preview_failures)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )

    with pytest.raises(DocumentSessionError) as raised:
        session.exit_application(ExitApplicationRequest())

    assert raised.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state.status is DocumentStatus.CLOSING
    closed = session.continue_exit_application()
    assert closed.status is DocumentStatus.CLOSED
    assert events == expected_events


def test_wait_preserves_completed_output_and_receipt_until_export_close(
    tmp_path: Path,
) -> None:
    output = tmp_path / "successful-output.mp4"
    output_bytes = b"already-published-output"
    output.write_bytes(output_bytes)
    session = _open_linked_session(tmp_path)
    export = _LifecycleExport([], active=True)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=export)

    session.exit_application(
        ExitApplicationRequest(active_export_action=ExitExportAction.WAIT)
    )
    receipt = object()
    export.receipt = receipt
    export.active = False
    assert export.receipt is receipt
    assert output.read_bytes() == output_bytes

    closed = session.continue_exit_application()

    assert closed.status is DocumentStatus.CLOSED
    assert export.receipt is None
    assert output.read_bytes() == output_bytes


def test_stale_export_action_is_accepted_when_job_is_already_terminal(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    export = _LifecycleExport([], active=False)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=export)

    closed = session.exit_application(
        ExitApplicationRequest(active_export_action=ExitExportAction.CANCEL)
    )

    assert closed.status is DocumentStatus.CLOSED
    assert export.cancel_calls == 0
    assert export.close_calls == 1


def test_export_appearing_after_exit_gate_uses_conservative_wait(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    export = _LifecycleExport(
        [],
        active=False,
        active_observations=[False, True],
    )
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=export)

    waiting = session.exit_application(ExitApplicationRequest())

    assert waiting.status is DocumentStatus.CLOSING
    assert waiting.last_error is None
    assert export.active_queries == 2
    assert export.cancel_calls == export.close_calls == 0

    closed = session.continue_exit_application()
    assert closed.status is DocumentStatus.CLOSED
    assert export.cancel_calls == 0


def test_close_and_exit_continuations_cannot_cross_pending_destinations(
    tmp_path: Path,
) -> None:
    exit_session = _open_linked_session(tmp_path)
    exit_export = _LifecycleExport([], active=True)
    exit_session_id = exit_session.state.session_id
    assert exit_session_id is not None
    exit_session.attach_child_coordinators(
        session_id=exit_session_id,
        export=exit_export,
    )
    exit_pending = exit_session.exit_application(
        ExitApplicationRequest(active_export_action=ExitExportAction.WAIT)
    )

    with pytest.raises(DocumentSessionError) as close_cross:
        exit_session.continue_close_project()

    assert close_cross.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert exit_session.state == exit_pending
    assert exit_export.close_calls == 0

    close_session = _open_linked_session(tmp_path)
    close_export = _LifecycleExport([], close_failures=1)
    close_session_id = close_session.state.session_id
    assert close_session_id is not None
    close_session.attach_child_coordinators(
        session_id=close_session_id,
        export=close_export,
    )
    with pytest.raises(DocumentSessionError):
        close_session.close_project(CloseProjectRequest())
    close_pending = close_session.state

    with pytest.raises(DocumentSessionError) as exit_cross:
        close_session.continue_exit_application()

    assert exit_cross.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert close_session.state == close_pending
    assert close_export.close_calls == 1


def test_closed_is_irreversible_and_all_document_intents_have_no_effects(
    tmp_path: Path,
) -> None:
    path = tmp_path / "closed-source.movix"
    new_target = tmp_path / "closed-new.movix"
    save_as_target = tmp_path / "closed-save-as.movix"
    source_bytes = _project_bytes(make_linked_av_scenario().project)
    storage = FakeProjectStorage({path: source_bytes})
    operation_ids = _IdentityFactory(
        "open-closed",
        "exit-closed",
        "must-not-consume",
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids,
    )
    session.open_project(OpenProjectRequest(path))
    child = _LifecycleExport([])
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=child)
    session.exit_application(ExitApplicationRequest())
    closed = session.state
    effects = storage.effects
    child_counts = (child.active_queries, child.cancel_calls, child.close_calls)
    assert operation_ids.calls == 2

    operations = (
        lambda: session.new_project(
            NewProjectRequest(new_target, "Blocked", replace_existing=False)
        ),
        lambda: session.open_project(OpenProjectRequest(path)),
        session.save_project,
        lambda: session.save_project_as(
            SaveAsProjectRequest(save_as_target, replace_existing=False)
        ),
        lambda: session.close_project(CloseProjectRequest()),
        lambda: session.exit_application(ExitApplicationRequest()),
        session.continue_close_project,
        session.continue_document_switch,
        session.continue_exit_application,
        lambda: session.attach_child_coordinators(
            session_id=session_id,
            export=_LifecycleExport([]),
        ),
        session.guard_persistent_mutation,
        session.refresh_project_state,
    )
    for operation in operations:
        with pytest.raises(DocumentSessionError) as raised:
            operation()
        assert raised.value.code is DocumentSessionErrorCode.OPERATION_ACTIVE
        assert session.state == closed
        assert storage.effects == effects
        assert operation_ids.calls == 2
        assert (
            child.active_queries,
            child.cancel_calls,
            child.close_calls,
        ) == child_counts

    assert storage.read_file(path) == source_bytes
    assert new_target not in storage.paths
    assert save_as_target not in storage.paths


def test_old_editing_session_is_stably_stale_after_application_exit(
    tmp_path: Path,
) -> None:
    session = _open_linked_session(tmp_path)
    project = session.current_project
    editing = session.timeline_edit_session
    assert project is not None and editing is not None
    before_project = project.to_dict()

    session.exit_application(ExitApplicationRequest())
    closed = session.state
    for result in (
        editing.move("clip-video-left", new_start=Time.seconds(1)),
        editing.undo(),
        editing.redo(),
    ):
        assert not result.accepted
        assert isinstance(result.error, EditingError)
        assert result.error.code == DocumentSessionErrorCode.OPERATION_STALE.value
        assert session.state == closed
    assert project.to_dict() == before_project


def test_dirty_save_then_exit_reuses_caller_preserved_cancel_action(
    tmp_path: Path,
) -> None:
    path = tmp_path / "save-then-exit.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    editing = session.timeline_edit_session
    assert editing is not None
    assert editing.move("clip-video-left", new_start=Time.seconds(1)).accepted
    export = _LifecycleExport([], active=True)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(session_id=session_id, export=export)
    request = ExitApplicationRequest(
        active_export_action=ExitExportAction.CANCEL
    )

    with pytest.raises(DocumentSessionError) as dirty:
        session.exit_application(request)

    assert dirty.value.code is DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED
    assert export.cancel_calls == 0
    saved = session.save_project()
    assert saved.status is DocumentStatus.READY and not saved.is_dirty

    waiting = session.exit_application(request)
    assert waiting.status is DocumentStatus.CLOSING
    assert export.cancel_calls == 1
    export.active = False
    assert session.continue_exit_application().status is DocumentStatus.CLOSED


class _GatedCancelBackend:
    def __init__(self) -> None:
        self.started = Event()
        self.release = Event()
        self.cancel_calls = 0
        self.close_calls = 0

    def run(self, request: object, callbacks: object) -> object:
        del request
        self.started.set()
        if not self.release.wait(timeout=2):
            raise RuntimeError("gated export backend timed out")
        if callbacks.cancelled():  # type: ignore[attr-defined]
            raise ExportBackendError(
                ExportBackendErrorCode.CANCELLED,
                "Gated export accepted cancellation",
                ExportPhase.RENDER,
            )
        raise RuntimeError("gated export was released without cancellation")

    def cancel(self, job_id: str) -> None:
        assert job_id
        self.cancel_calls += 1

    def close(self) -> None:
        self.close_calls += 1


def test_real_export_coordinator_cancel_terminal_and_exit_continuation(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario()
    path = tmp_path / "real-coordinator-exit.movix"
    session = DocumentSession(
        storage=FakeProjectStorage({path: _project_bytes(scenario.project)})
    )
    session.open_project(OpenProjectRequest(path))
    project = session.current_project
    timeline_id = session.state.timeline_id
    session_id = session.state.session_id
    assert project is not None and timeline_id is not None and session_id is not None
    backend = _GatedCancelBackend()
    coordinator = ExportCoordinator(
        project=project,
        timeline_id=timeline_id,
        backend=backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(None),
    )
    session.attach_child_coordinators(
        session_id=session_id,
        export=coordinator,
    )
    coordinator.start(
        preset_id=ExportPresetId.LANDSCAPE_1080P_V0_1,
        target_path=str(tmp_path / "cancelled-output.mp4"),
        replace_existing=False,
    )
    assert backend.started.wait(timeout=2)

    try:
        waiting = session.exit_application(
            ExitApplicationRequest(active_export_action=ExitExportAction.CANCEL)
        )

        assert waiting.status is DocumentStatus.CLOSING
        assert coordinator.has_active_job
        assert coordinator.state.status is ExportStatus.CANCELLING
        assert backend.cancel_calls == 1
        assert session.continue_exit_application() == waiting
        assert backend.cancel_calls == 1

        backend.release.set()
        terminal = coordinator.wait_for_terminal(timeout=2)
        assert terminal.status is ExportStatus.CANCELLED
        assert not coordinator.has_active_job

        closed = session.continue_exit_application()
        assert closed.status is DocumentStatus.CLOSED
        assert coordinator.is_closed
        assert backend.close_calls == 1
        assert coordinator.retained_worker_count == 0
    finally:
        backend.release.set()
        if not coordinator.is_closed:
            coordinator.close()


def _event_gated_export_coordinator(
    project: Project,
    timeline_id: str,
) -> tuple[ExportCoordinator, _EventGatedTerminalBackend]:
    backend = _EventGatedTerminalBackend()
    coordinator = ExportCoordinator(
        project=project,
        timeline_id=timeline_id,
        backend=backend,
        profile_family=STANDARD_H264_SDR_V1,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(None),
    )
    return coordinator, backend


def _open_linked_session(tmp_path: Path) -> DocumentSession:
    path = tmp_path / "linked.movix"
    storage = FakeProjectStorage(
        {path: _project_bytes(make_linked_av_scenario().project)}
    )
    session = DocumentSession(storage=storage)
    session.open_project(OpenProjectRequest(path))
    return session


def _invoke_document_switch(
    session: DocumentSession,
    kind: str,
    candidate_path: Path,
    *,
    discard_dirty: bool = False,
) -> DocumentState:
    if kind == "new":
        return session.new_project(
            NewProjectRequest(
                candidate_path,
                "Candidate",
                replace_existing=False,
                discard_dirty=discard_dirty,
            )
        )
    if kind == "open":
        return session.open_project(
            OpenProjectRequest(
                candidate_path,
                discard_dirty=discard_dirty,
            )
        )
    raise AssertionError(f"Unknown document switch kind: {kind}")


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
