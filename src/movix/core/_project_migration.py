from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType

from ._legacy_v02_materialization import _clone_stream, _clone_track
from ._project_json import project_from_dict
from ._project_json_v03 import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _TARGET_PROJECT_JSON_LEGACY_SCHEMAS,
    _TARGET_PROJECT_JSON_SCHEMA,
    _freeze_json_details,
    _format_from_core,
    _target_project_semantic_document,
    target_project_from_dict,
)
from ._sequence_program import ProgramSettings
from ._target_project import _TargetProject
from ._target_timeline import _TargetTimeline
from ._types import EntityId, JSONValue
from .errors import CoreError
from .models import AVClipLink, Project


class ProjectMigrationMode(str, Enum):
    USE_EXISTING_GRAPH = "use_existing_graph"
    CREATE_EMPTY_GRAPH = "create_empty_graph"


@dataclass(frozen=True, slots=True)
class ProjectMigrationIntent:
    mode: ProjectMigrationMode
    sequence_id: EntityId
    sequence_name: str
    timeline_id: EntityId
    timeline_name: str | None
    program_settings: ProgramSettings

    def __post_init__(self) -> None:
        if not isinstance(self.mode, ProjectMigrationMode):
            raise TypeError("mode must be a ProjectMigrationMode")
        _validate_dto_id(self.sequence_id, "sequence_id")
        _validate_dto_id(self.timeline_id, "timeline_id")
        if not isinstance(self.sequence_name, str):
            raise TypeError("sequence_name must be a string")
        if not isinstance(self.program_settings, ProgramSettings):
            raise TypeError("program_settings must be a ProgramSettings")
        if self.mode == ProjectMigrationMode.USE_EXISTING_GRAPH:
            if self.timeline_name is not None:
                raise ValueError(
                    "timeline_name must be None when using an existing graph"
                )
        elif not isinstance(self.timeline_name, str):
            raise TypeError(
                "timeline_name must be a string when creating an empty graph"
            )


class ProjectMigrationKind(str, Enum):
    LOSSLESS_EXISTING_GRAPH = "lossless_existing_graph"
    EXPLICIT_EMPTY_GRAPH = "explicit_empty_graph"


@dataclass(frozen=True, slots=True)
class ProjectMigrationResult:
    project: _TargetProject
    source_schema: str
    target_schema: str
    kind: ProjectMigrationKind
    source_timeline_id: EntityId | None

    def __post_init__(self) -> None:
        if not isinstance(self.project, _TargetProject):
            raise TypeError("project must be a _TargetProject")
        if self.source_schema not in _TARGET_PROJECT_JSON_LEGACY_SCHEMAS:
            raise ValueError("source_schema must be a supported legacy schema")
        if self.target_schema != _TARGET_PROJECT_JSON_SCHEMA:
            raise ValueError("target_schema must be movix.project.v0.3")
        if not isinstance(self.kind, ProjectMigrationKind):
            raise TypeError("kind must be a ProjectMigrationKind")
        if self.source_timeline_id is not None:
            _validate_dto_id(self.source_timeline_id, "source_timeline_id")


class ProjectMigrationErrorCode(str, Enum):
    PARAMETERS_REQUIRED = "project_migration_parameters_required"
    PARAMETER_INVALID = "project_migration_parameter_invalid"
    TIMELINE_TARGET_MISMATCH = "project_migration_timeline_target_mismatch"
    EDIT_RATE_MISMATCH = "project_migration_edit_rate_mismatch"
    TIMELINE_COUNT_UNSUPPORTED = (
        "project_migration_timeline_count_unsupported"
    )
    CONTENT_UNREPRESENTABLE = "project_migration_content_unrepresentable"
    VERIFICATION_FAILED = "project_migration_verification_failed"


class ProjectMigrationError(Exception):
    def __init__(
        self,
        code: ProjectMigrationErrorCode,
        message: str,
        *,
        path: str | None = None,
        entity_id: EntityId | None = None,
        details: Mapping[str, JSONValue] | None = None,
        cause_code: str | None = None,
        cause_path: str | None = None,
    ) -> None:
        super().__init__(message)
        if not isinstance(code, ProjectMigrationErrorCode):
            raise TypeError("code must be a ProjectMigrationErrorCode")
        if not isinstance(message, str):
            raise TypeError("message must be a string")
        self.code = code
        self.message = message
        self.path = path
        self.entity_id = entity_id
        self._details = dict(_freeze_json_details(details))
        self.cause_code = cause_code
        self.cause_path = cause_path

    @property
    def details(self) -> Mapping[str, JSONValue]:
        return MappingProxyType(deepcopy(self._details))


def migrate_legacy_project(
    data: object,
    *,
    intent: ProjectMigrationIntent,
) -> ProjectMigrationResult:
    if not isinstance(intent, ProjectMigrationIntent):
        raise ProjectMigrationError(
            ProjectMigrationErrorCode.PARAMETER_INVALID,
            "intent must be a ProjectMigrationIntent",
            path="intent",
            details={"value_type": type(intent).__name__},
        )
    if not isinstance(data, Mapping):
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Legacy Project JSON must be an object",
            path="project",
            details={"value_type": type(data).__name__},
        )
    if "schema" not in data:
        raise ProjectFormatError(
            ProjectFormatErrorCode.MISSING_FIELD,
            "Legacy Project JSON is missing schema",
            path="schema",
            details={"field": "schema"},
        )
    schema = data["schema"]
    if not isinstance(schema, str):
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Project JSON schema must be a string",
            path="schema",
            details={"value_type": type(schema).__name__},
        )
    if schema not in _TARGET_PROJECT_JSON_LEGACY_SCHEMAS:
        if schema == _TARGET_PROJECT_JSON_SCHEMA:
            raise ProjectMigrationError(
                ProjectMigrationErrorCode.PARAMETER_INVALID,
                "migrate_legacy_project only accepts legacy schemas",
                path="schema",
                details={"schema": schema},
            )
        raise ProjectFormatError(
            ProjectFormatErrorCode.UNSUPPORTED_SCHEMA,
            "Unsupported Project JSON schema",
            path="schema",
            details={"schema": schema},
        )

    legacy_project = _parse_legacy_project(data)
    timeline_count = len(legacy_project.timelines)
    if timeline_count > 1:
        raise ProjectMigrationError(
            ProjectMigrationErrorCode.TIMELINE_COUNT_UNSUPPORTED,
            "Multiple legacy Timelines cannot be represented by v0.3",
            path="timelines",
            details={"timeline_count": timeline_count},
        )
    try:
        if timeline_count == 0:
            if intent.mode != ProjectMigrationMode.CREATE_EMPTY_GRAPH:
                raise ProjectMigrationError(
                    ProjectMigrationErrorCode.TIMELINE_TARGET_MISMATCH,
                    "A zero-Timeline Project requires CREATE_EMPTY_GRAPH",
                    path="intent.mode",
                    details={"timeline_count": 0, "mode": intent.mode.value},
                )
            project = _build_empty_target(legacy_project, intent)
            kind = ProjectMigrationKind.EXPLICIT_EMPTY_GRAPH
            source_timeline_id = None
        else:
            if intent.mode != ProjectMigrationMode.USE_EXISTING_GRAPH:
                raise ProjectMigrationError(
                    ProjectMigrationErrorCode.TIMELINE_TARGET_MISMATCH,
                    "A single-Timeline Project requires USE_EXISTING_GRAPH",
                    path="intent.mode",
                    details={"timeline_count": 1, "mode": intent.mode.value},
                )
            source_timeline = legacy_project.timelines[0]
            if source_timeline.id != intent.timeline_id:
                raise ProjectMigrationError(
                    ProjectMigrationErrorCode.TIMELINE_TARGET_MISMATCH,
                    "Explicit Timeline identity does not match the legacy graph",
                    path="intent.timeline_id",
                    entity_id=intent.timeline_id,
                    details={"source_timeline_id": source_timeline.id},
                )
            if source_timeline.edit_rate != intent.program_settings.edit_rate:
                raise ProjectMigrationError(
                    ProjectMigrationErrorCode.EDIT_RATE_MISMATCH,
                    "ProgramSettings edit rate does not match the legacy Timeline",
                    path="intent.program_settings.edit_rate",
                    entity_id=source_timeline.id,
                    details={
                        "source_edit_rate": repr(source_timeline.edit_rate),
                        "intent_edit_rate": repr(intent.program_settings.edit_rate),
                    },
                )
            project = _build_existing_target(legacy_project, intent)
            kind = ProjectMigrationKind.LOSSLESS_EXISTING_GRAPH
            source_timeline_id = source_timeline.id
    except ProjectMigrationError:
        raise
    except CoreError as error:
        raise ProjectMigrationError(
            ProjectMigrationErrorCode.VERIFICATION_FAILED,
            "Migrated Project candidate failed complete Core validation",
            path=error.path,
            entity_id=error.entity_id,
            details={"cause_details": dict(error.details)},
            cause_code=error.code.value,
            cause_path=error.path,
        ) from error

    _verify_migration(project)
    return ProjectMigrationResult(
        project=project,
        source_schema=schema,
        target_schema=_TARGET_PROJECT_JSON_SCHEMA,
        kind=kind,
        source_timeline_id=source_timeline_id,
    )


def _parse_legacy_project(data: object) -> Project:
    try:
        return project_from_dict(data)
    except CoreError as error:
        raise _format_from_core(error) from error


def _build_empty_target(
    legacy_project: Project, intent: ProjectMigrationIntent
) -> _TargetProject:
    assert isinstance(intent.timeline_name, str)
    target = _TargetProject.create(
        name=legacy_project.name,
        sequence_name=intent.sequence_name,
        timeline_name=intent.timeline_name,
        program_settings=intent.program_settings,
        project_id=legacy_project.id,
        sequence_id=intent.sequence_id,
        timeline_id=intent.timeline_id,
        metadata=legacy_project.metadata,
    )
    _clone_assets_into(legacy_project, target)
    target.validate()
    return target


def _build_existing_target(
    legacy_project: Project, intent: ProjectMigrationIntent
) -> _TargetProject:
    source = legacy_project.timelines[0]
    target = _TargetProject.create(
        name=legacy_project.name,
        sequence_name=intent.sequence_name,
        timeline_name=source.name,
        program_settings=intent.program_settings,
        project_id=legacy_project.id,
        sequence_id=intent.sequence_id,
        timeline_id=source.id,
        metadata=legacy_project.metadata,
    )
    _clone_assets_into(legacy_project, target)
    target._replace_timeline(
        _TargetTimeline(
            id=source.id,
            name=source.name,
            tracks=tuple(_clone_track(track) for track in source.tracks),
            metadata=source.metadata,
            av_clip_links=tuple(
                AVClipLink(
                    id=link.id,
                    video_clip_id=link.video_clip_id,
                    audio_clip_id=link.audio_clip_id,
                )
                for link in source.av_clip_links
            ),
        )
    )
    target.validate()
    return target


def _clone_assets_into(source: Project, target: _TargetProject) -> None:
    for asset in source.assets:
        target.add_asset(
            asset_id=asset.id,
            name=asset.name,
            uri=asset.uri,
            streams=tuple(_clone_stream(stream) for stream in asset.streams),
            metadata=asset.metadata,
        )


def _verify_migration(project: _TargetProject) -> None:
    try:
        before = _target_project_semantic_document(project)
        reloaded = target_project_from_dict(deepcopy(before))
        after = _target_project_semantic_document(reloaded)
    except (CoreError, ProjectFormatError) as error:
        raise ProjectMigrationError(
            ProjectMigrationErrorCode.VERIFICATION_FAILED,
            "Migrated Project failed target round-trip verification",
            path=getattr(error, "path", None),
            entity_id=getattr(error, "entity_id", None),
            cause_code=getattr(getattr(error, "code", None), "value", None),
            cause_path=getattr(error, "path", None),
        ) from error
    if before != after:
        raise ProjectMigrationError(
            ProjectMigrationErrorCode.VERIFICATION_FAILED,
            "Migrated Project changed during target round-trip verification",
        )


def _validate_dto_id(value: object, field_name: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
