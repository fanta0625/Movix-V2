from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

import movix.app as app
import movix.app._command_context as command_context
import movix.app.command_router as command_router
from movix.app._command_context import _CommandContextProvider
from movix.app.av_preview import AVPreviewCoordinator
from movix.app.command_router import (
    CommandOwnerError,
    CommandInvocation,
    CommandResultStatus,
    CommandRouter,
)
from movix.app.command_state import (
    CommandId,
    CommandInteractionContext,
    CommandStateCoordinator,
    FocusScope,
    SelectionSummary,
    ExportCommandObservation,
)
from movix.app.document_session import (
    CloseProjectRequest,
    DocumentSession,
    DocumentSessionError,
    DocumentSessionErrorCode,
    DocumentStatus,
    ExitApplicationRequest,
    OpenProjectRequest,
)
from movix.app.playback import PlaybackStatus
from movix.app.playback_fakes import (
    FakeAudioDecoder,
    FakeAudioDevice,
    FakePlaybackClock,
    FakeVideoDecoder,
)
from movix.app.project_storage import ProjectPublishRequest
from movix.app.project_storage_fakes import FakeProjectStorage
from movix.editing import TimelineEditSession
from movix.core import FrameRate, Time

from tests.core.support import make_linked_av_scenario


class _InteractionReader:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> CommandInteractionContext:
        self.calls += 1
        return CommandInteractionContext(
            focus_scope=FocusScope.GLOBAL,
            modal_active=False,
            timeline_drag_active=False,
            selection=SelectionSummary(),
            media_panel_visible=self.calls % 2 == 0,
            export_panel_visible=False,
            theme_light_active=True,
            canvas_preset_selected=True,
        )


def _stable_interaction() -> CommandInteractionContext:
    return CommandInteractionContext(
        focus_scope=FocusScope.GLOBAL,
        modal_active=False,
        timeline_drag_active=False,
        selection=SelectionSummary(),
        media_panel_visible=False,
        export_panel_visible=False,
        theme_light_active=True,
        canvas_preset_selected=True,
    )


class _CloseProbe:
    def __init__(self, *, failures: int = 0) -> None:
        self.failures = failures
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1
        if self.failures > 0:
            self.failures -= 1
            raise RuntimeError("close remains pending")

    @property
    def has_active_job(self) -> bool:
        return False

    def cancel(self) -> None:
        return None


class _ExportPortProbe:
    def __init__(
        self,
        *,
        session_id: str,
        project_id: str,
        timeline_id: str,
    ) -> None:
        self.session_id = session_id
        self.project_id = project_id
        self.timeline_id = timeline_id
        self.close_calls = 0

    def observe(self) -> ExportCommandObservation:
        return ExportCommandObservation(None, False, None, None)

    def start(
        self,
        *,
        target: Path,
        replace_existing: bool,
    ) -> CommandOwnerError | None:
        del target, replace_existing
        return None

    def cancel(self) -> CommandOwnerError | None:
        return None

    def retry(self) -> CommandOwnerError | None:
        return None

    def close(self) -> None:
        self.close_calls += 1


class _ResolvingStorage(FakeProjectStorage):
    def __init__(self, files: dict[Path, bytes]) -> None:
        super().__init__(files)
        self.provider: _CommandContextProvider | None = None
        self.contexts = []

    def publish(self, request: ProjectPublishRequest):
        assert self.provider is not None
        self.contexts.append(self.provider.resolve())
        return super().publish(request)


def _absolute(name: str) -> Path:
    return Path.cwd() / name


def _project_bytes() -> bytes:
    return json.dumps(
        make_linked_av_scenario().project.to_dict(),
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")


def _ready_session(
    *,
    source_name: str = "command-context-ready.movix",
    session_ids: tuple[str, ...] = ("context-session-1",),
) -> tuple[DocumentSession, FakeProjectStorage]:
    source = _absolute(source_name)
    storage = FakeProjectStorage({source: _project_bytes()})
    identities = iter(session_ids)
    session = DocumentSession(
        storage=storage,
        session_id_factory=identities.__next__,
    )
    session.open_project(OpenProjectRequest(source))
    assert session.state.status is DocumentStatus.READY
    return session, storage


def _provider(
    session: DocumentSession,
    reader: _InteractionReader | None = None,
) -> tuple[_CommandContextProvider, _InteractionReader]:
    actual_reader = _InteractionReader() if reader is None else reader
    return (
        _CommandContextProvider(
            document_session=session,
            interaction_provider=actual_reader,
        ),
        actual_reader,
    )


def _router(provider: _CommandContextProvider) -> CommandRouter:
    return CommandRouter(
        command_state=CommandStateCoordinator(
            available_commands=tuple(
                route.command_id
                for route in command_router._COMMAND_ROUTES
                if route.visible
            )
        ),
        context_provider=provider,
    )


def _preview_for(session: DocumentSession) -> AVPreviewCoordinator:
    state = session.state
    project = session.current_project
    assert project is not None
    assert state.timeline_id is not None
    return AVPreviewCoordinator(
        project=project,
        timeline_id=state.timeline_id,
        clock=FakePlaybackClock(),
    )


def _export_for(session: DocumentSession, **overrides: str) -> _ExportPortProbe:
    state = session.state
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    return _ExportPortProbe(
        session_id=overrides.get("session_id", state.session_id),
        project_id=overrides.get("project_id", state.project_id),
        timeline_id=overrides.get("timeline_id", state.timeline_id),
    )


def test_provider_constructor_and_interaction_boundary_are_strict() -> None:
    session, _ = _ready_session()

    with pytest.raises(TypeError, match="document_session"):
        _CommandContextProvider(  # type: ignore[arg-type]
            document_session=object(),
            interaction_provider=_InteractionReader(),
        )
    with pytest.raises(TypeError, match="interaction_provider"):
        _CommandContextProvider(  # type: ignore[arg-type]
            document_session=session,
            interaction_provider=object(),
        )
    with pytest.raises(TypeError, match="accept no arguments"):
        _CommandContextProvider(
            document_session=session,
            interaction_provider=lambda required: required,  # type: ignore[return-value]
        )

    provider = _CommandContextProvider(
        document_session=session,
        interaction_provider=lambda: object(),  # type: ignore[return-value]
    )
    with pytest.raises(TypeError, match="CommandInteractionContext"):
        provider.resolve()


def test_no_document_and_empty_exit_never_create_a_runtime_bundle() -> None:
    provider, reader = _provider(DocumentSession(storage=FakeProjectStorage()))
    before_exit = provider.resolve()

    session = before_exit.document_session
    assert before_exit.timeline_editing is None
    assert before_exit.preview is None
    assert before_exit.export is None
    assert provider._bundle is None  # type: ignore[attr-defined]

    session.exit_application(ExitApplicationRequest())
    after_exit = provider.resolve()

    assert session.state.status is DocumentStatus.CLOSED
    assert after_exit.timeline_editing is None
    assert after_exit.preview is None
    assert after_exit.export is None
    assert provider._bundle is None  # type: ignore[attr-defined]
    assert reader.calls == 2


def test_ready_resolve_materializes_once_but_context_and_interaction_are_fresh() -> None:
    session, _ = _ready_session()
    provider, reader = _provider(session)

    first = provider.resolve()
    second = provider.resolve()

    assert first is not second
    assert first.interaction is not second.interaction
    assert first.interaction.media_panel_visible is False
    assert second.interaction.media_panel_visible is True
    assert first.timeline_editing is not None
    assert second.timeline_editing is first.timeline_editing
    assert first.timeline_editing.editing_session is session.timeline_edit_session
    assert first.timeline_editing.project is session.current_project
    assert first.preview is second.preview is None
    assert first.export is second.export is None
    assert provider._bundle is not None  # type: ignore[attr-defined]
    assert reader.calls == 2


def test_router_snapshot_materializes_the_first_ready_owner() -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    router = _router(provider)

    snapshot = router.snapshot()

    bundle = provider._bundle  # type: ignore[attr-defined]
    assert snapshot.session_id == session.state.session_id
    assert bundle is not None
    assert bundle.timeline_editing.project is session.current_project
    assert bundle.timeline_editing.editing_session is session.timeline_edit_session
    assert bundle.preview is bundle.timeline_editing.av_preview is None


def test_router_snapshot_a_materializes_the_first_ready_owner() -> None:
    session, _ = _ready_session()
    provider = _CommandContextProvider(
        document_session=session,
        interaction_provider=_stable_interaction,
    )
    router = _router(provider)
    state = session.state

    result = router.dispatch(
        CommandInvocation(
            CommandId.VIEW_MEDIA_PANEL,
            state.session_id,
            state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert provider._bundle is not None  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "status",
    (
        DocumentStatus.OPENING,
        DocumentStatus.SAVING,
        DocumentStatus.CLOSING,
    ),
)
def test_non_ready_first_observation_does_not_materialize_an_owner(
    status: DocumentStatus,
) -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    session._status = status  # type: ignore[attr-defined]

    context = provider.resolve()

    assert context.timeline_editing is None
    assert context.preview is None
    assert context.export is None
    assert provider._bundle is None  # type: ignore[attr-defined]


def test_ready_saving_ready_keeps_all_runtime_references_identical() -> None:
    source = _absolute("command-context-saving.movix")
    storage = _ResolvingStorage({source: _project_bytes()})
    session = DocumentSession(
        storage=storage,
        session_id_factory=lambda: "context-save-session",
    )
    session.open_project(OpenProjectRequest(source))
    provider, _ = _provider(session)
    router = _router(provider)
    before_attach = router.snapshot()
    preview = _preview_for(session)
    export = _export_for(session)
    session_id = session.state.session_id
    assert session_id is not None
    attached = session.attach_child_coordinators(
        session_id=session_id,
        preview=preview,
    )
    provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=session_id,
        preview=preview,
        export=export,
    )
    after_attach = router.snapshot()
    before = provider.resolve()
    editing_session = session.timeline_edit_session
    assert editing_session is not None
    assert attached.state_revision == before_attach.document_revision + 1
    assert after_attach.document_revision == attached.state_revision
    assert before.preview is preview
    assert before.timeline_editing is not None
    assert before.timeline_editing.av_preview is preview
    assert editing_session.move("clip-video-left", new_start=Time.seconds(1)).accepted
    storage.provider = provider

    session.save_project()

    during = storage.contexts
    after = provider.resolve()
    assert len(during) == 1
    assert during[0].timeline_editing is before.timeline_editing is after.timeline_editing
    assert during[0].preview is before.preview is after.preview is preview
    assert after.timeline_editing is not None
    assert after.timeline_editing.av_preview is preview
    assert during[0].export is before.export is after.export is export
    assert export.close_calls == 0
    assert session.state.status is DocumentStatus.READY


def test_document_switch_opening_keeps_old_bundle_then_ready_replaces_it() -> None:
    old_source = _absolute("command-context-switch-old.movix")
    new_source = _absolute("command-context-switch-new.movix")
    storage = FakeProjectStorage(
        {
            old_source: _project_bytes(),
            new_source: _project_bytes(),
        }
    )
    session_ids = iter(("context-old-session", "context-new-session"))
    session = DocumentSession(
        storage=storage,
        session_id_factory=session_ids.__next__,
    )
    session.open_project(OpenProjectRequest(old_source))
    provider, _ = _provider(session)
    old_context = provider.resolve()
    old_bundle = provider._bundle  # type: ignore[attr-defined]
    old_editing = old_context.timeline_editing
    assert old_bundle is not None and old_editing is not None
    preview = _preview_for(session)
    export = _export_for(session)
    provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=session.state.session_id or "",
        preview=preview,
        export=export,
    )
    old_bundle = provider._bundle  # type: ignore[attr-defined]
    probe = _CloseProbe(failures=1)
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        export=probe,
    )

    with pytest.raises(DocumentSessionError) as pending:
        session.open_project(OpenProjectRequest(new_source, discard_dirty=True))
    assert pending.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state.status is DocumentStatus.OPENING
    opening_context = provider.resolve()

    assert opening_context.timeline_editing is old_editing
    assert opening_context.preview is preview
    assert opening_context.export is export
    assert provider._bundle is old_bundle  # type: ignore[attr-defined]
    assert probe.close_calls == 1

    session.continue_document_switch()
    ready_context = provider.resolve()

    assert session.state.status is DocumentStatus.READY
    assert ready_context.timeline_editing is not None
    assert ready_context.timeline_editing is not old_editing
    assert ready_context.preview is None
    assert ready_context.export is None
    assert provider._bundle is not old_bundle  # type: ignore[attr-defined]
    assert ready_context.timeline_editing.editing_session is session.timeline_edit_session
    assert probe.close_calls == 2


def test_closing_partial_close_keeps_bound_preview_until_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    before = provider.resolve()
    bundle = provider._bundle  # type: ignore[attr-defined]
    project = session.current_project
    timeline_id = session.state.timeline_id
    session_id = session.state.session_id
    assert (
        before.timeline_editing is not None
        and bundle is not None
        and project is not None
        and timeline_id is not None
        and session_id is not None
    )
    audio_decoder = FakeAudioDecoder()
    preview = AVPreviewCoordinator(
        project=project,
        timeline_id=timeline_id,
        clock=FakePlaybackClock(),
        audio_device=FakeAudioDevice(),
        audio_decoder=audio_decoder,
        video_decoder=FakeVideoDecoder(),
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
    export = _export_for(session)
    provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=session_id,
        preview=preview,
        export=export,
    )
    bound_bundle = provider._bundle  # type: ignore[attr-defined]
    assert bound_bundle is not bundle
    assert bound_bundle is not None

    with pytest.raises(DocumentSessionError) as pending:
        session.close_project(CloseProjectRequest())
    assert pending.value.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
    assert session.state.status is DocumentStatus.CLOSING

    first = provider.resolve()
    second = provider.resolve()

    assert first.timeline_editing is second.timeline_editing is before.timeline_editing
    assert first.preview is second.preview is preview
    assert first.export is second.export is export
    assert first.timeline_editing is not None
    assert first.timeline_editing.av_preview is preview
    assert provider._bundle is bound_bundle  # type: ignore[attr-defined]
    assert preview.state.playback_status is not PlaybackStatus.CLOSED
    assert close_calls == 1

    session.continue_close_project()
    terminal = provider.resolve()

    assert terminal.timeline_editing is terminal.preview is terminal.export is None
    assert provider._bundle is None  # type: ignore[attr-defined]
    assert preview.state.playback_status is PlaybackStatus.CLOSED
    assert export.close_calls == 0
    assert close_calls == 2


@pytest.mark.parametrize("terminal", ("close", "exit"))
def test_close_and_exit_terminals_drop_runtime_references(terminal: str) -> None:
    session, _ = _ready_session(source_name=f"command-context-{terminal}.movix")
    provider, _ = _provider(session)
    before = provider.resolve()
    old_editing = before.timeline_editing
    session_id = session.state.session_id
    assert old_editing is not None and session_id is not None
    preview = _preview_for(session)
    export = _export_for(session)
    provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=session_id,
        preview=preview,
        export=export,
    )

    if terminal == "close":
        session.close_project(CloseProjectRequest())
        expected_status = DocumentStatus.NO_DOCUMENT
    else:
        session.exit_application(ExitApplicationRequest())
        expected_status = DocumentStatus.CLOSED
    after = provider.resolve()

    assert session.state.status is expected_status
    assert after.timeline_editing is after.preview is after.export is None
    assert provider._bundle is None  # type: ignore[attr-defined]
    assert old_editing.editing_session is not None
    assert export.close_calls == 0


@pytest.mark.parametrize("mismatch", ("project", "timeline", "editing_session"))
def test_same_session_bundle_identity_mismatches_are_rejected(
    mismatch: str,
) -> None:
    session, _ = _ready_session(source_name=f"command-context-{mismatch}.movix")
    provider, _ = _provider(session)
    context = provider.resolve()
    bundle = provider._bundle  # type: ignore[attr-defined]
    editing = context.timeline_editing
    assert bundle is not None and editing is not None

    if mismatch == "project":
        editing._project = make_linked_av_scenario().project  # type: ignore[attr-defined]
    elif mismatch == "timeline":
        editing._timeline_id = "different-timeline"  # type: ignore[attr-defined]
    else:
        project = session.current_project
        timeline_id = session.state.timeline_id
        assert project is not None and timeline_id is not None
        editing._session = TimelineEditSession(  # type: ignore[attr-defined]
            project=project,
            timeline_id=timeline_id,
        )

    with pytest.raises(ValueError, match="runtime timeline_editing"):
        provider.resolve()
    assert provider._bundle is bundle  # type: ignore[attr-defined]


def test_preview_binding_publishes_the_same_object_to_bundle_and_context() -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    before = provider.resolve()
    editing = before.timeline_editing
    session_id = session.state.session_id
    assert editing is not None and session_id is not None
    preview = _preview_for(session)

    first = provider._bind_preview(session_id=session_id, preview=preview)  # type: ignore[attr-defined]
    bundle = provider._bundle  # type: ignore[attr-defined]
    second = provider._bind_preview(session_id=session_id, preview=preview)  # type: ignore[attr-defined]
    context = provider.resolve()

    assert first is second is preview
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert context.timeline_editing is editing
    assert context.preview is preview
    assert context.timeline_editing.av_preview is context.preview


def test_runtime_tuple_binding_publishes_exact_owners_and_is_idempotent() -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    before = provider.resolve()
    session_id = session.state.session_id
    assert session_id is not None and before.timeline_editing is not None
    preview = _preview_for(session)
    export = _export_for(session)

    first = provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=session_id,
        preview=preview,
        export=export,
    )
    bundle = provider._bundle  # type: ignore[attr-defined]
    second = provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=session_id,
        preview=preview,
        export=export,
    )
    context = provider.resolve()

    assert first == second == (preview, export)
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert bundle is not None
    assert bundle.preview is preview
    assert bundle.export is export
    assert context.preview is preview
    assert context.export is export
    assert context.timeline_editing is before.timeline_editing
    assert context.timeline_editing.av_preview is preview
    assert export.close_calls == 0


def test_runtime_tuple_binding_can_complete_existing_preview_only_bundle() -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    provider.resolve()
    session_id = session.state.session_id
    assert session_id is not None
    preview = _preview_for(session)
    export = _export_for(session)
    provider._bind_preview(session_id=session_id, preview=preview)  # type: ignore[attr-defined]
    preview_only = provider._bundle  # type: ignore[attr-defined]

    provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=session_id,
        preview=preview,
        export=export,
    )

    bound = provider._bundle  # type: ignore[attr-defined]
    assert bound is not preview_only
    assert bound is not None
    assert bound.preview is preview
    assert bound.export is export


@pytest.mark.parametrize(
    ("case", "expected"),
    (
        ("stale", "stale"),
        ("project", "project_id"),
        ("timeline", "timeline_id"),
        ("preview_project", "active Project"),
        ("preview_timeline", "active Timeline"),
        ("unbind", "unbind"),
    ),
)
def test_runtime_tuple_binding_failures_are_atomic(
    case: str,
    expected: str,
) -> None:
    session, _ = _ready_session(source_name=f"runtime-bind-{case}.movix")
    provider, _ = _provider(session)
    context = provider.resolve()
    original_bundle = provider._bundle  # type: ignore[attr-defined]
    session_id = session.state.session_id
    assert original_bundle is not None
    assert context.timeline_editing is not None
    assert session_id is not None
    preview = _preview_for(session)
    export: object = _export_for(session)
    bind_session = session_id

    if case == "stale":
        bind_session = "stale-session"
    elif case == "project":
        export = _export_for(session, project_id="different-project")
    elif case == "timeline":
        export = _export_for(session, timeline_id="different-timeline")
    elif case == "preview_project":
        preview = AVPreviewCoordinator(
            project=make_linked_av_scenario().project,
            timeline_id="timeline-1",
            clock=FakePlaybackClock(),
        )
    elif case == "preview_timeline":
        project = session.current_project
        assert project is not None
        other = project.create_timeline(name="Other", edit_rate=FrameRate(24))
        preview = AVPreviewCoordinator(
            project=project,
            timeline_id=other.id,
            clock=FakePlaybackClock(),
        )
    else:
        export = None

    with pytest.raises((TypeError, ValueError), match=expected):
        provider._bind_runtime(  # type: ignore[attr-defined]
            session_id=bind_session,
            preview=preview,
            export=export,  # type: ignore[arg-type]
        )

    assert provider._bundle is original_bundle  # type: ignore[attr-defined]
    assert original_bundle.preview is None
    assert original_bundle.export is None
    assert context.timeline_editing.av_preview is None
    if isinstance(export, _ExportPortProbe):
        assert export.close_calls == 0


def test_runtime_tuple_binding_rejects_replacement_and_export_only_bundle() -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    context = provider.resolve()
    session_id = session.state.session_id
    assert context.timeline_editing is not None and session_id is not None
    preview = _preview_for(session)
    export = _export_for(session)
    with pytest.raises(ValueError, match="without preview"):
        command_context._SessionRuntimeBundle(
            session_id=session_id,
            project_id=export.project_id,
            timeline_id=export.timeline_id,
            timeline_editing=context.timeline_editing,
            preview=None,
            export=export,
        )
    provider._bind_runtime(  # type: ignore[attr-defined]
        session_id=session_id,
        preview=preview,
        export=export,
    )
    bound_bundle = provider._bundle  # type: ignore[attr-defined]

    with pytest.raises(ValueError, match="replace the runtime preview"):
        provider._bind_runtime(  # type: ignore[attr-defined]
            session_id=session_id,
            preview=_preview_for(session),
            export=export,
        )
    with pytest.raises(ValueError, match="replace the runtime export"):
        provider._bind_runtime(  # type: ignore[attr-defined]
            session_id=session_id,
            preview=preview,
            export=_export_for(session),
        )
    assert provider._bundle is bound_bundle  # type: ignore[attr-defined]
    assert context.timeline_editing.av_preview is preview
    assert export.close_calls == 0


@pytest.mark.parametrize("mismatch", ("project", "timeline"))
def test_bound_preview_identity_mismatches_are_rejected_without_mutating_bundle(
    mismatch: str,
) -> None:
    session, _ = _ready_session(
        source_name=f"command-context-preview-{mismatch}.movix"
    )
    provider, _ = _provider(session)
    context = provider.resolve()
    bundle = provider._bundle  # type: ignore[attr-defined]
    editing = context.timeline_editing
    session_id = session.state.session_id
    assert bundle is not None and editing is not None and session_id is not None
    preview = _preview_for(session)
    provider._bind_preview(session_id=session_id, preview=preview)  # type: ignore[attr-defined]
    bound_bundle = provider._bundle  # type: ignore[attr-defined]
    assert bound_bundle is not None

    if mismatch == "project":
        preview._project = make_linked_av_scenario().project  # type: ignore[attr-defined]
        expected = "active Project"
    else:
        preview._timeline_id = "different-timeline"  # type: ignore[attr-defined]
        expected = "active Timeline"

    with pytest.raises(ValueError, match=expected):
        provider.resolve()

    assert provider._bundle is bound_bundle  # type: ignore[attr-defined]
    assert bound_bundle.preview is preview
    assert editing.av_preview is preview


def test_preview_binding_failures_are_atomic_and_never_close_staged_preview() -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    context = provider.resolve()
    bundle = provider._bundle  # type: ignore[attr-defined]
    editing = context.timeline_editing
    session_id = session.state.session_id
    assert bundle is not None and editing is not None and session_id is not None
    matching_preview = _preview_for(session)

    with pytest.raises(ValueError, match="stale"):
        provider._bind_preview(  # type: ignore[attr-defined]
            session_id="stale-session",
            preview=matching_preview,
        )
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert editing.av_preview is None
    assert matching_preview.state.playback_status is PlaybackStatus.PAUSED

    with pytest.raises(ValueError, match="unbind"):
        provider._bind_preview(session_id=session_id, preview=None)  # type: ignore[attr-defined]
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert editing.av_preview is None

    other_project_preview = AVPreviewCoordinator(
        project=make_linked_av_scenario().project,
        timeline_id="timeline-1",
        clock=FakePlaybackClock(),
    )
    with pytest.raises(ValueError, match="active Project"):
        provider._bind_preview(  # type: ignore[attr-defined]
            session_id=session_id,
            preview=other_project_preview,
        )
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert editing.av_preview is None

    project = session.current_project
    assert project is not None
    other_timeline = project.create_timeline(
        name="Other Timeline",
        edit_rate=FrameRate(24, 1),
    )
    other_timeline_preview = AVPreviewCoordinator(
        project=project,
        timeline_id=other_timeline.id,
        clock=FakePlaybackClock(),
    )
    with pytest.raises(ValueError, match="active Timeline"):
        provider._bind_preview(  # type: ignore[attr-defined]
            session_id=session_id,
            preview=other_timeline_preview,
        )
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert editing.av_preview is None

    provider._bind_preview(session_id=session_id, preview=matching_preview)  # type: ignore[attr-defined]
    bound_bundle = provider._bundle  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="replace"):
        provider._bind_preview(  # type: ignore[attr-defined]
            session_id=session_id,
            preview=_preview_for(session),
        )
    assert provider._bundle is bound_bundle  # type: ignore[attr-defined]
    assert editing.av_preview is matching_preview


def test_coordinator_construction_failure_leaves_no_half_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)

    def fail_constructor(**_kwargs: object) -> object:
        raise RuntimeError("coordinator construction failed")

    monkeypatch.setattr(command_context, "TimelineEditCoordinator", fail_constructor)

    with pytest.raises(RuntimeError, match="construction failed"):
        provider.resolve()
    assert provider._bundle is None  # type: ignore[attr-defined]


def test_stale_attach_without_binding_leaves_bundle_unchanged() -> None:
    session, _ = _ready_session()
    provider, _ = _provider(session)
    before = provider.resolve()
    before_state = session.state
    bundle = provider._bundle  # type: ignore[attr-defined]
    assert bundle is not None and before.timeline_editing is not None

    staged_preview = _CloseProbe()
    with pytest.raises(DocumentSessionError) as stale_attach:
        session.attach_child_coordinators(
            session_id="stale-session",
            preview=staged_preview,
    )
    assert stale_attach.value.code is DocumentSessionErrorCode.OPERATION_STALE
    assert staged_preview.close_calls == 0
    assert session.state == before_state
    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert bundle.preview is before.timeline_editing.av_preview is None
    after = provider.resolve()

    assert provider._bundle is bundle  # type: ignore[attr-defined]
    assert after.timeline_editing is before.timeline_editing
    assert after.preview is before.preview is None
    assert after.export is before.export is None


def test_private_runtime_stays_out_of_public_api_and_forbidden_dependencies() -> None:
    package_root = Path(__file__).resolve().parents[2] / "src" / "movix" / "app"
    source = "\n".join(
        (package_root / name).read_text(encoding="utf-8")
        for name in ("_command_context.py", "timeline_editing.py")
    )

    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert "_CommandContextProvider" not in app.__all__
    assert "_SessionRuntimeBundle" not in app.__all__
    assert not hasattr(app, "_CommandContextProvider")
    assert not hasattr(app, "_SessionRuntimeBundle")
    namespace: dict[str, object] = {}
    with pytest.raises(ImportError):
        exec("from movix.app import _CommandContextProvider", namespace)
    for forbidden in ("PySide6", "PyAV", "movix.export", "movix.ui.qt"):
        assert forbidden not in source
