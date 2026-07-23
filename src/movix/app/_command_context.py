from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from inspect import signature

from movix.core import EntityId, Project
from movix.editing import TimelineEditSession

from .av_preview import AVPreviewCoordinator
from .command_router import (
    CommandExportPort,
    CommandRouteContext,
    _validate_export_port,
)
from .command_state import CommandInteractionContext
from .document_session import DocumentSession, DocumentState, DocumentStatus
from .timeline_editing import TimelineEditCoordinator


@dataclass(frozen=True, slots=True)
class _SessionRuntimeBundle:
    """The current session's runtime references, never document truth."""

    session_id: str
    project_id: EntityId
    timeline_id: EntityId
    timeline_editing: TimelineEditCoordinator
    preview: AVPreviewCoordinator | None = None
    export: CommandExportPort | None = None

    def __post_init__(self) -> None:
        _validate_identity(self.session_id, "session_id")
        _validate_identity(self.project_id, "project_id")
        _validate_identity(self.timeline_id, "timeline_id")
        if not isinstance(self.timeline_editing, TimelineEditCoordinator):
            raise TypeError(
                "timeline_editing must be a TimelineEditCoordinator"
            )
        if self.preview is not None and not isinstance(
            self.preview,
            AVPreviewCoordinator,
        ):
            raise TypeError("preview must be an AVPreviewCoordinator or None")
        if self.preview is not self.timeline_editing.av_preview:
            raise ValueError(
                "bundle preview must match timeline_editing.av_preview"
            )
        if self.export is not None:
            if self.preview is None:
                raise ValueError("runtime bundle cannot retain export without preview")
            _validate_export_port(self.export)
            _validate_export_identity(
                self.export,
                session_id=self.session_id,
                project_id=self.project_id,
                timeline_id=self.timeline_id,
            )


class _CommandContextProvider:
    """Build fresh router contexts from one DocumentSession and runtime bundle."""

    __slots__ = ("_document_session", "_interaction_provider", "_bundle")

    def __init__(
        self,
        *,
        document_session: DocumentSession,
        interaction_provider: Callable[[], CommandInteractionContext],
    ) -> None:
        if not isinstance(document_session, DocumentSession):
            raise TypeError("document_session must be a DocumentSession")
        _validate_zero_argument_callable(
            interaction_provider,
            "interaction_provider",
        )
        self._document_session = document_session
        self._interaction_provider = interaction_provider
        self._bundle: _SessionRuntimeBundle | None = None

    def resolve(self) -> CommandRouteContext:
        interaction = self._read_interaction()
        document_state, project, editing_session = self._read_document()

        if project is None:
            self._resolve_without_active_project(
                document_state=document_state,
                editing_session=editing_session,
            )
            return CommandRouteContext(
                document_session=self._document_session,
                timeline_editing=None,
                preview=None,
                export=None,
                interaction=interaction,
            )

        session_id, project_id, timeline_id = _validate_active_document(
            document_state=document_state,
            project=project,
            editing_session=editing_session,
        )
        if document_state.status is DocumentStatus.READY:
            bundle = self._resolve_ready_bundle(
                session_id=session_id,
                project_id=project_id,
                timeline_id=timeline_id,
                project=project,
                editing_session=editing_session,
            )
        elif document_state.status in {
            DocumentStatus.OPENING,
            DocumentStatus.SAVING,
            DocumentStatus.CLOSING,
        }:
            bundle = self._bundle
            if bundle is not None:
                self._validate_bundle(
                    bundle=bundle,
                    session_id=session_id,
                    project_id=project_id,
                    timeline_id=timeline_id,
                    project=project,
                    editing_session=editing_session,
                )
        else:
            raise ValueError("an active Project requires an active DocumentStatus")

        return CommandRouteContext(
            document_session=self._document_session,
            timeline_editing=None if bundle is None else bundle.timeline_editing,
            preview=None if bundle is None else bundle.preview,
            export=None if bundle is None else bundle.export,
            interaction=interaction,
        )

    def _bind_preview(
        self,
        *,
        session_id: str,
        preview: AVPreviewCoordinator | None,
    ) -> AVPreviewCoordinator:
        """Publish a staged same-session preview without replacing its editor."""

        _validate_identity(session_id, "session_id")
        if preview is None:
            raise ValueError("preview binding cannot be used to unbind")
        if not isinstance(preview, AVPreviewCoordinator):
            raise TypeError("preview binding requires an AVPreviewCoordinator")

        document_state, project, editing_session = self._read_document()
        if project is None:
            raise ValueError("preview binding requires an active Project")
        active_session_id, project_id, timeline_id = _validate_active_document(
            document_state=document_state,
            project=project,
            editing_session=editing_session,
        )
        if document_state.status is not DocumentStatus.READY:
            raise ValueError("preview binding requires a READY document")
        if session_id != active_session_id:
            raise ValueError("preview binding session_id is stale")
        bundle = self._bundle
        if bundle is None:
            raise ValueError("preview binding requires the current runtime bundle")
        self._validate_bundle(
            bundle=bundle,
            session_id=active_session_id,
            project_id=project_id,
            timeline_id=timeline_id,
            project=project,
            editing_session=editing_session,
        )

        if bundle.preview is not None and bundle.preview is not preview:
            raise ValueError("preview binding cannot replace the runtime preview")
        if preview.project is not project:
            raise ValueError("preview binding must use the active Project")
        if preview.timeline_id != timeline_id:
            raise ValueError("preview binding must use the active Timeline")
        bound_preview = bundle.timeline_editing._bind_av_preview(preview)
        if bundle.preview is None:
            self._bundle = replace(bundle, preview=bound_preview)
        return bound_preview

    def _bind_runtime(
        self,
        *,
        session_id: str,
        preview: AVPreviewCoordinator,
        export: CommandExportPort,
    ) -> tuple[AVPreviewCoordinator, CommandExportPort]:
        """Atomically publish one same-session preview/export owner tuple."""

        _validate_identity(session_id, "session_id")
        if not isinstance(preview, AVPreviewCoordinator):
            raise TypeError("runtime binding requires an AVPreviewCoordinator")
        if export is None:
            raise ValueError("runtime binding cannot be used to unbind export")
        _validate_export_port(export)

        document_state, project, editing_session = self._read_document()
        if project is None:
            raise ValueError("runtime binding requires an active Project")
        active_session_id, project_id, timeline_id = _validate_active_document(
            document_state=document_state,
            project=project,
            editing_session=editing_session,
        )
        if document_state.status is not DocumentStatus.READY:
            raise ValueError("runtime binding requires a READY document")
        if session_id != active_session_id:
            raise ValueError("runtime binding session_id is stale")
        bundle = self._bundle
        if bundle is None:
            raise ValueError("runtime binding requires the current runtime bundle")
        self._validate_bundle(
            bundle=bundle,
            session_id=active_session_id,
            project_id=project_id,
            timeline_id=timeline_id,
            project=project,
            editing_session=editing_session,
        )

        # Validate the complete staged tuple before publishing either reference.
        if preview.project is not project:
            raise ValueError("runtime preview must use the active Project")
        if preview.timeline_id != timeline_id:
            raise ValueError("runtime preview must use the active Timeline")
        _validate_export_identity(
            export,
            session_id=active_session_id,
            project_id=project_id,
            timeline_id=timeline_id,
        )
        if bundle.preview is not None and bundle.preview is not preview:
            raise ValueError("runtime binding cannot replace the runtime preview")
        if bundle.export is not None and bundle.export is not export:
            raise ValueError("runtime binding cannot replace the runtime export owner")

        bound_preview = bundle.timeline_editing._bind_av_preview(preview)
        if bundle.preview is None or bundle.export is None:
            self._bundle = replace(
                bundle,
                preview=bound_preview,
                export=export,
            )
        return bound_preview, export

    def _resolve_ready_bundle(
        self,
        *,
        session_id: str,
        project_id: EntityId,
        timeline_id: EntityId,
        project: Project,
        editing_session: TimelineEditSession,
    ) -> _SessionRuntimeBundle:
        bundle = self._bundle
        if bundle is not None and bundle.session_id == session_id:
            self._validate_bundle(
                bundle=bundle,
                session_id=session_id,
                project_id=project_id,
                timeline_id=timeline_id,
                project=project,
                editing_session=editing_session,
            )
            return bundle

        # A new READY session must never receive an old session's owner.  Clear
        # the old strong reference before creating the new minimal coordinator;
        # if construction fails, no partially-created bundle remains cached.
        self._bundle = None
        timeline_editing = TimelineEditCoordinator(
            project=project,
            timeline_id=timeline_id,
            editing_session=editing_session,
            av_preview=None,
        )
        bundle = _SessionRuntimeBundle(
            session_id=session_id,
            project_id=project_id,
            timeline_id=timeline_id,
            timeline_editing=timeline_editing,
        )
        self._bundle = bundle
        return bundle

    def _read_document(
        self,
    ) -> tuple[DocumentState, Project | None, TimelineEditSession | None]:
        document_state = self._document_session.state
        if not isinstance(document_state, DocumentState):
            raise TypeError("document_session.state must be a DocumentState")
        project = self._document_session.current_project
        if project is not None and not isinstance(project, Project):
            raise TypeError("document_session.current_project must be a Project or None")
        editing_session = self._document_session.timeline_edit_session
        if editing_session is not None and not isinstance(
            editing_session,
            TimelineEditSession,
        ):
            raise TypeError(
                "document_session.timeline_edit_session must be a "
                "TimelineEditSession or None"
            )
        return document_state, project, editing_session

    def _read_interaction(self) -> CommandInteractionContext:
        interaction = self._interaction_provider()
        if not isinstance(interaction, CommandInteractionContext):
            raise TypeError(
                "interaction_provider() must return CommandInteractionContext"
            )
        return interaction

    def _resolve_without_active_project(
        self,
        *,
        document_state: DocumentState,
        editing_session: TimelineEditSession | None,
    ) -> None:
        if editing_session is not None:
            raise ValueError(
                "a document without an active Project cannot retain an editing session"
            )
        if document_state.status in {
            DocumentStatus.NO_DOCUMENT,
            DocumentStatus.CLOSED,
        }:
            self._bundle = None
            return
        if document_state.status is DocumentStatus.OPENING and self._bundle is None:
            return
        raise ValueError(
            "an inactive Project is incompatible with the current runtime bundle"
        )

    def _validate_bundle(
        self,
        *,
        bundle: _SessionRuntimeBundle,
        session_id: str,
        project_id: EntityId,
        timeline_id: EntityId,
        project: Project,
        editing_session: TimelineEditSession,
    ) -> None:
        if bundle.session_id != session_id:
            raise ValueError("runtime bundle session_id does not match DocumentSession")
        if bundle.project_id != project_id:
            raise ValueError("runtime bundle project_id does not match DocumentSession")
        if bundle.timeline_id != timeline_id:
            raise ValueError("runtime bundle timeline_id does not match DocumentSession")
        timeline_editing = bundle.timeline_editing
        if timeline_editing.project is not project:
            raise ValueError("runtime timeline_editing must use the active Project")
        if timeline_editing.timeline_id != timeline_id:
            raise ValueError("runtime timeline_editing must use the active Timeline")
        if timeline_editing.editing_session is not editing_session:
            raise ValueError(
                "runtime timeline_editing must use the DocumentSession editing session"
            )
        if bundle.preview is not None:
            if bundle.preview.project is not project:
                raise ValueError("runtime preview must use the active Project")
            if bundle.preview.timeline_id != timeline_id:
                raise ValueError("runtime preview must use the active Timeline")
        if bundle.preview is not timeline_editing.av_preview:
            raise ValueError(
                "runtime bundle preview must match timeline_editing.av_preview"
            )
        if bundle.export is not None:
            if bundle.preview is None:
                raise ValueError("runtime bundle cannot retain export without preview")
            _validate_export_port(bundle.export)
            _validate_export_identity(
                bundle.export,
                session_id=session_id,
                project_id=project_id,
                timeline_id=timeline_id,
            )


def _validate_active_document(
    *,
    document_state: DocumentState,
    project: Project,
    editing_session: TimelineEditSession | None,
) -> tuple[str, EntityId, EntityId]:
    if document_state.status not in {
        DocumentStatus.OPENING,
        DocumentStatus.READY,
        DocumentStatus.SAVING,
        DocumentStatus.CLOSING,
    }:
        raise ValueError("an active Project requires an active DocumentStatus")
    session_id = document_state.session_id
    project_id = document_state.project_id
    timeline_id = document_state.timeline_id
    if session_id is None or project_id is None or timeline_id is None:
        raise ValueError("active document identity must be complete")
    _validate_identity(session_id, "document_state.session_id")
    _validate_identity(project_id, "document_state.project_id")
    _validate_identity(timeline_id, "document_state.timeline_id")
    if project.id != project_id:
        raise ValueError("Project identity does not match DocumentState")
    if not any(timeline.id == timeline_id for timeline in project.timelines):
        raise ValueError("Timeline identity does not match the active Project")
    if editing_session is None:
        raise ValueError("an active document requires its TimelineEditSession")
    if editing_session.project is not project:
        raise ValueError("DocumentSession editing session must use the active Project")
    if editing_session.timeline_id != timeline_id:
        raise ValueError("DocumentSession editing session must use the active Timeline")
    return session_id, project_id, timeline_id


def _validate_zero_argument_callable(value: object, field: str) -> None:
    if not callable(value):
        raise TypeError(f"{field} must be callable")
    try:
        signature(value).bind()
    except (TypeError, ValueError) as error:
        raise TypeError(f"{field} must accept no arguments") from error


def _validate_export_identity(
    export: CommandExportPort,
    *,
    session_id: str,
    project_id: EntityId,
    timeline_id: EntityId,
) -> None:
    if export.session_id != session_id:
        raise ValueError("runtime export session_id does not match DocumentSession")
    if export.project_id != project_id:
        raise ValueError("runtime export project_id does not match DocumentSession")
    if export.timeline_id != timeline_id:
        raise ValueError("runtime export timeline_id does not match DocumentSession")


def _validate_identity(value: object, field: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    if not value.strip():
        raise ValueError(f"{field} must be non-empty")
