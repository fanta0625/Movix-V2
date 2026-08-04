from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Callable, Protocol
from uuid import uuid4

from movix.core import (
    EntityId,
    FrameRate,
    ProgramSettings,
    Project,
    ProjectFormatError,
    ProjectFormatErrorCode,
    ProjectMigrationError,
    ProjectMigrationErrorCode,
    ProjectMigrationIntent,
    ProjectMigrationMode,
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
    migrate_legacy_project,
    PROJECT_JSON_LEGACY_SCHEMAS,
    PROJECT_JSON_SCHEMA,
)
from movix.core._project_json import project_from_dict as _legacy_project_from_dict

from .project_session import (
    DocumentSourceKind,
    ProjectSession,
    ProjectSessionError,
    ProjectSessionErrorCode,
    ProjectSessionObservation,
    ProjectSessionOperationResult,
    ProjectSessionOperationStatus,
    ProjectSessionStatus,
    _PreparedClose,
    _PreparedCloseSave,
    _PreparedSave,
    _CloseStateRejection,
    _CompletedCloseState,
    _CompletedSaveState,
    _FrozenCloseSaveCandidate,
    _ProjectSessionExitObservation,
    _StageProjectSessionRequest,
    _StagedProjectSession,
    _stage_project_session,
)
from .project_storage import (
    ProjectStorageError,
    _PrepareProjectPublicationRequest,
    _PreparedProjectPublicationPlan,
    _PreparedProjectPublicationPort,
    _ProjectPathIdentity,
    _ProjectPathIdentityPort,
    _ProjectPathInspectionPurpose,
    _ProjectPublicationDisposition,
    _StandardLibraryPreparedProjectStorage,
    _StandardLibraryProjectPathIdentityPort,
)


class WorkspaceStatus(str, Enum):
    ACTIVE = "active"
    EXIT_PREPARING = "exit_preparing"
    EXITING = "exiting"
    CLOSED = "closed"


class ProjectTabStatus(str, Enum):
    READY = "ready"
    SAVING = "saving"
    CLOSE_PREPARING = "close_preparing"
    CLOSING = "closing"


class WorkspaceOperationKind(str, Enum):
    NEW_PROJECT = "new_project"
    OPEN_PROJECT = "open_project"
    OPEN_RECENT = "open_recent"
    SAVE_PROJECT = "save_project"
    SAVE_PROJECT_AS = "save_project_as"
    SWITCH_CURRENT_TAB = "switch_current_tab"
    REORDER_TABS = "reorder_tabs"
    CLOSE_TAB = "close_tab"
    EXIT_APPLICATION = "exit_application"


class WorkspaceOperationPhase(str, Enum):
    PREPARING = "preparing"
    WAITING_FOR_DECISION = "waiting_for_decision"
    WAITING_FOR_TASK = "waiting_for_task"
    LOADING = "loading"
    PUBLISHING = "publishing"
    COMMITTING = "committing"
    TEARING_DOWN = "tearing_down"


class WorkspaceOperationErrorCode(str, Enum):
    NOT_ACTIVE = "workspace_not_active"
    EXIT_IN_PROGRESS = "workspace_exit_in_progress"
    OPERATION_ACTIVE = "workspace_operation_active"
    OPERATION_STALE = "workspace_operation_stale"
    TAB_UNKNOWN = "workspace_tab_unknown"
    TAB_NOT_READY = "workspace_tab_not_ready"
    PATH_INVALID = "workspace_path_invalid"
    PATH_IDENTITY_UNAVAILABLE = "workspace_path_identity_unavailable"
    PATH_IDENTITY_CHANGED = "workspace_path_identity_changed"
    PATH_OWNED_BY_OTHER_TAB = "workspace_path_owned_by_other_tab"
    PATH_RESERVED = "workspace_path_reserved"
    CLOSE_BLOCKED = "workspace_close_blocked"
    EXIT_PLAN_INVALID = "workspace_exit_plan_invalid"
    EXPORT_SLOT_OCCUPIED = "workspace_export_slot_occupied"


@dataclass(frozen=True, slots=True)
class WorkspaceOperationError(Exception):
    code: WorkspaceOperationErrorCode
    message: str
    phase: WorkspaceOperationPhase
    workspace_id: EntityId
    operation_id: EntityId | None = None
    tab_id: EntityId | None = None
    session_id: EntityId | None = None
    runtime_id: EntityId | None = None
    path: Path | None = None
    cause_code: str | None = None
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        Exception.__init__(self, self.message)


class WorkspaceLifecycleResultStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    PENDING = "pending"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class WorkspaceLifecyclePendingKind(str, Enum):
    DECISION_REQUIRED = "decision_required"
    EXIT_EXECUTION = "exit_execution"
    CHILD_TERMINAL = "child_terminal"


class WorkspaceLifecycleContinuationKind(str, Enum):
    LEGACY_MIGRATION = "legacy_migration"
    CLOSE_DIRTY = "close_dirty"
    CLOSE_TASK = "close_task"
    EXIT_APPLICATION = "exit_application"


class ExitTabDecision(str, Enum):
    SAVE = "save"
    DISCARD = "discard"


class ExitLifecycleDependencyAction(str, Enum):
    WAIT = "wait"


class ExitTaskKind(str, Enum):
    EXPORT = "export"
    AI = "ai"
    MEDIA = "media"


class ExitTaskPhase(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLATION_REQUESTED = "cancellation_requested"
    CANDIDATE_READY = "candidate_ready"
    APPLYING = "applying"
    COMMITTING = "committing"


class ExitTaskAction(str, Enum):
    WAIT = "wait"
    CANCEL = "cancel"
    ABANDON = "abandon"


class CloseTaskAction(str, Enum):
    WAIT = "wait"
    CANCEL = "cancel"
    RETURN_TO_EDITING = "return_to_editing"


class ExportSlotStatus(str, Enum):
    FREE = "free"
    OCCUPIED = "occupied"


@dataclass(frozen=True, slots=True)
class ExportSlotState:
    status: ExportSlotStatus = ExportSlotStatus.FREE
    tab_id: EntityId | None = None
    job_id: EntityId | None = None


@dataclass(frozen=True, slots=True)
class ProjectTabState:
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    status: ProjectTabStatus
    tab_revision: int
    session_revision: int
    project_revision: int
    runtime_revision: int
    display_name: str
    path: Path
    source_kind: DocumentSourceKind
    is_dirty: bool
    is_current: bool
    operation_id: EntityId | None
    has_attention: bool


@dataclass(frozen=True, slots=True)
class WorkspaceOperationState:
    operation_id: EntityId
    kind: WorkspaceOperationKind
    phase: WorkspaceOperationPhase
    origin_tab_id: EntityId | None = None
    target_tab_id: EntityId | None = None
    cancellable: bool = False
    error: WorkspaceOperationError | None = None


@dataclass(frozen=True, slots=True)
class WorkspaceState:
    workspace_id: EntityId
    status: WorkspaceStatus
    workspace_revision: int
    tabs: tuple[ProjectTabState, ...]
    current_tab_id: EntityId | None
    operations: tuple[WorkspaceOperationState, ...]
    export_slot: ExportSlotState
    operation_error: WorkspaceOperationError | None
    exit_delivery: ExitLifecycleDelivery | None = None

    def __post_init__(self) -> None:
        if self.exit_delivery is None:
            return
        delivery = self.exit_delivery
        if not isinstance(delivery, ExitLifecycleDelivery):
            raise TypeError("exit_delivery must be an ExitLifecycleDelivery or None")
        if delivery.workspace_id != self.workspace_id:
            raise ValueError("Exit delivery workspace_id must match Workspace state")
        exit_operations = tuple(
            operation
            for operation in self.operations
            if operation.kind is WorkspaceOperationKind.EXIT_APPLICATION
        )
        if self.status is WorkspaceStatus.CLOSED:
            if exit_operations:
                raise ValueError("CLOSED Workspace cannot retain an Exit operation")
            if (
                delivery.result_status is not WorkspaceLifecycleResultStatus.COMMITTED
                or delivery.pending_kind is not None
            ):
                raise ValueError("CLOSED Workspace requires terminal Exit delivery")
            return
        if len(exit_operations) != 1:
            raise ValueError("active Exit delivery requires one Exit operation")
        operation = exit_operations[0]
        if operation.operation_id != delivery.operation_id:
            raise ValueError("Exit delivery operation_id must match Exit operation")
        if operation.cancellable is not (delivery.continuation is not None):
            raise ValueError(
                "Exit operation cancellable must match its AVAILABLE continuation"
            )
        if self.status is WorkspaceStatus.EXITING:
            if (
                delivery.pending_kind is not WorkspaceLifecyclePendingKind.CHILD_TERMINAL
                or delivery.continuation is not None
                or delivery.continuation_claimed
                or operation.phase is not WorkspaceOperationPhase.TEARING_DOWN
            ):
                raise ValueError("EXITING Workspace has an invalid Exit delivery")
            return
        if self.status is not WorkspaceStatus.EXIT_PREPARING:
            raise ValueError("Exit delivery requires an Exit Workspace status")
        if delivery.continuation_claimed:
            if operation.phase not in {
                WorkspaceOperationPhase.PREPARING,
                WorkspaceOperationPhase.PUBLISHING,
            }:
                raise ValueError("claimed Return requires an active Exit-owned Save")
            if not any(tab.status is ProjectTabStatus.SAVING for tab in self.tabs):
                raise ValueError("claimed Return requires a SAVING Project tab")
        elif delivery.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED:
            if operation.phase is not WorkspaceOperationPhase.WAITING_FOR_DECISION:
                raise ValueError("Exit decision delivery requires decision phase")
        elif delivery.pending_kind is WorkspaceLifecyclePendingKind.EXIT_EXECUTION:
            if operation.phase not in {
                WorkspaceOperationPhase.PREPARING,
                WorkspaceOperationPhase.PUBLISHING,
            }:
                raise ValueError("Exit execution delivery has an invalid phase")
            if (
                operation.phase is WorkspaceOperationPhase.PUBLISHING
                and not any(
                    tab.status is ProjectTabStatus.SAVING for tab in self.tabs
                )
            ):
                raise ValueError("PUBLISHING Exit requires a SAVING Project tab")
        elif delivery.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL:
            if (
                delivery.continuation is None
                or delivery.continuation_claimed
                or operation.phase is not WorkspaceOperationPhase.WAITING_FOR_TASK
            ):
                raise ValueError("Exit Wait delivery requires waiting phase")


@dataclass(frozen=True, slots=True)
class LegacyTimelineObservation:
    timeline_id: EntityId
    name: str
    edit_rate: FrameRate

    def __post_init__(self) -> None:
        _workspace_lifecycle_identity(self.timeline_id, "timeline_id")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not self.name or self.name != self.name.strip():
            raise ValueError("name must be a non-empty trimmed string")
        if not isinstance(self.edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")


@dataclass(frozen=True, slots=True)
class LegacyMigrationDecision:
    decision_id: EntityId
    operation_id: EntityId
    path: Path
    source_schema: str
    required_mode: ProjectMigrationMode
    sequence_id: EntityId
    timeline_id: EntityId
    source_timeline: LegacyTimelineObservation | None

    def __post_init__(self) -> None:
        _workspace_lifecycle_identity(self.decision_id, "decision_id")
        _workspace_lifecycle_identity(self.operation_id, "operation_id")
        _workspace_lifecycle_identity(self.sequence_id, "sequence_id")
        _workspace_lifecycle_identity(self.timeline_id, "timeline_id")
        if not isinstance(self.path, Path):
            raise TypeError("path must be a Path")
        if not self.path.is_absolute():
            raise ValueError("path must be absolute")
        if not isinstance(self.source_schema, str):
            raise TypeError("source_schema must be a string")
        if self.source_schema not in PROJECT_JSON_LEGACY_SCHEMAS:
            raise ValueError("source_schema must be a supported legacy schema")
        if not isinstance(self.required_mode, ProjectMigrationMode):
            raise TypeError("required_mode must be a ProjectMigrationMode")
        if self.source_timeline is not None and not isinstance(
            self.source_timeline, LegacyTimelineObservation
        ):
            raise TypeError(
                "source_timeline must be a LegacyTimelineObservation or None"
            )
        if self.required_mode is ProjectMigrationMode.CREATE_EMPTY_GRAPH:
            if self.source_timeline is not None:
                raise ValueError(
                    "CREATE_EMPTY_GRAPH must not include a source timeline"
                )
        elif self.source_timeline is None:
            raise ValueError("USE_EXISTING_GRAPH requires a source timeline")
        elif self.timeline_id != self.source_timeline.timeline_id:
            raise ValueError(
                "USE_EXISTING_GRAPH timeline_id must match the source timeline"
            )


@dataclass(frozen=True, slots=True)
class CloseDirtyDecision:
    decision_id: EntityId
    operation_id: EntityId
    tab_id: EntityId
    session_id: EntityId
    expected_tab_revision: int
    expected_session_revision: int
    runtime_id: EntityId
    expected_runtime_revision: int
    expected_runtime_generation: int
    semantic_sha256: str
    path: Path
    allowed: tuple[ExitTabDecision, ...]

    def __post_init__(self) -> None:
        _validate_close_decision_correlation(self)
        if not isinstance(self.semantic_sha256, str):
            raise TypeError("semantic_sha256 must be a string")
        if len(self.semantic_sha256) != 64 or any(
            character not in "0123456789abcdef"
            for character in self.semantic_sha256
        ):
            raise ValueError(
                "semantic_sha256 must be a 64-character lowercase hexadecimal digest"
            )
        if not isinstance(self.path, Path):
            raise TypeError("path must be a Path")
        if not self.path.is_absolute():
            raise ValueError("path must be absolute")
        if not isinstance(self.allowed, tuple):
            raise TypeError("allowed must be a tuple")
        if not self.allowed:
            raise ValueError("allowed must not be empty")
        if not all(isinstance(value, ExitTabDecision) for value in self.allowed):
            raise TypeError("allowed must contain only ExitTabDecision values")
        if len(set(self.allowed)) != len(self.allowed):
            raise ValueError("allowed must not contain duplicates")


@dataclass(frozen=True, slots=True)
class CloseTaskDecision:
    decision_id: EntityId
    operation_id: EntityId
    tab_id: EntityId
    session_id: EntityId
    expected_tab_revision: int
    expected_session_revision: int
    runtime_id: EntityId
    expected_runtime_revision: int
    expected_runtime_generation: int
    task_observation_id: EntityId
    allowed: tuple[CloseTaskAction, ...]

    def __post_init__(self) -> None:
        _validate_close_decision_correlation(self)
        _workspace_lifecycle_identity(
            self.task_observation_id, "task_observation_id"
        )
        if not isinstance(self.allowed, tuple):
            raise TypeError("allowed must be a tuple")
        if not self.allowed:
            raise ValueError("allowed must not be empty")
        if not all(isinstance(value, CloseTaskAction) for value in self.allowed):
            raise TypeError("allowed must contain only CloseTaskAction values")
        if len(set(self.allowed)) != len(self.allowed):
            raise ValueError("allowed must not contain duplicates")


@dataclass(frozen=True, slots=True)
class ExitLifecycleDependencyObservation:
    owner_operation_id: EntityId
    operation_kind: WorkspaceOperationKind
    status: ProjectSessionStatus
    display_label: str
    wait_summary: str
    allowed: tuple[ExitLifecycleDependencyAction, ...]

    def __post_init__(self) -> None:
        _workspace_lifecycle_identity(
            self.owner_operation_id, "owner_operation_id"
        )
        if not isinstance(self.operation_kind, WorkspaceOperationKind):
            raise TypeError("operation_kind must be a WorkspaceOperationKind")
        if not isinstance(self.status, ProjectSessionStatus):
            raise TypeError("status must be a ProjectSessionStatus")
        if (self.operation_kind, self.status) not in {
            (WorkspaceOperationKind.SAVE_PROJECT, ProjectSessionStatus.SAVING),
            (WorkspaceOperationKind.SAVE_PROJECT_AS, ProjectSessionStatus.SAVING),
            (
                WorkspaceOperationKind.CLOSE_TAB,
                ProjectSessionStatus.CLOSE_PREPARING,
            ),
            (WorkspaceOperationKind.CLOSE_TAB, ProjectSessionStatus.CLOSING),
        }:
            raise ValueError("operation_kind and status are not a lifecycle pair")
        _trimmed_text(self.display_label, "display_label")
        _trimmed_text(self.wait_summary, "wait_summary")
        if not isinstance(self.allowed, tuple):
            raise TypeError("allowed must be a tuple")
        if self.allowed != (ExitLifecycleDependencyAction.WAIT,):
            raise ValueError("lifecycle dependency allowed must be exactly WAIT")


@dataclass(frozen=True, slots=True)
class ExitTaskObservation:
    task_observation_id: EntityId
    kind: ExitTaskKind
    phase: ExitTaskPhase
    display_label: str
    phase_label: str
    allowed: tuple[ExitTaskAction, ...]
    action_summaries: tuple[tuple[ExitTaskAction, str], ...]

    def __post_init__(self) -> None:
        _workspace_lifecycle_identity(
            self.task_observation_id, "task_observation_id"
        )
        if not isinstance(self.kind, ExitTaskKind):
            raise TypeError("kind must be an ExitTaskKind")
        if not isinstance(self.phase, ExitTaskPhase):
            raise TypeError("phase must be an ExitTaskPhase")
        _trimmed_text(self.display_label, "display_label")
        _trimmed_text(self.phase_label, "phase_label")
        if not isinstance(self.allowed, tuple):
            raise TypeError("allowed must be a tuple")
        if not self.allowed:
            raise ValueError("allowed must not be empty")
        if not all(isinstance(value, ExitTaskAction) for value in self.allowed):
            raise TypeError("allowed must contain only ExitTaskAction values")
        if len(set(self.allowed)) != len(self.allowed):
            raise ValueError("allowed must not contain duplicates")
        ordered = tuple(
            action for action in ExitTaskAction if action in self.allowed
        )
        if self.allowed != ordered:
            raise ValueError("allowed must follow ExitTaskAction enum order")
        _validate_exit_task_actions(self.kind, self.phase, self.allowed)
        if not isinstance(self.action_summaries, tuple):
            raise TypeError("action_summaries must be a tuple")
        if any(
            not isinstance(item, tuple)
            or len(item) != 2
            or not isinstance(item[0], ExitTaskAction)
            for item in self.action_summaries
        ):
            raise TypeError(
                "action_summaries must contain (ExitTaskAction, str) tuples"
            )
        summary_actions = tuple(action for action, _ in self.action_summaries)
        if summary_actions != self.allowed:
            raise ValueError("action_summaries keys and order must equal allowed")
        for _, summary in self.action_summaries:
            _trimmed_text(summary, "action summary")


@dataclass(frozen=True, slots=True)
class ExitTabObservation:
    tab_id: EntityId
    session_id: EntityId
    expected_tab_revision: int
    expected_session_revision: int
    runtime_id: EntityId
    expected_runtime_revision: int
    expected_runtime_generation: int
    display_name: str
    path: Path
    is_dirty: bool
    semantic_sha256: str
    has_attention: bool
    allowed: tuple[ExitTabDecision, ...]
    lifecycle_dependency: ExitLifecycleDependencyObservation | None
    tasks: tuple[ExitTaskObservation, ...]

    def __post_init__(self) -> None:
        for field_name in ("tab_id", "session_id", "runtime_id"):
            _workspace_lifecycle_identity(getattr(self, field_name), field_name)
        for field_name in (
            "expected_tab_revision",
            "expected_session_revision",
            "expected_runtime_revision",
            "expected_runtime_generation",
        ):
            _revision(getattr(self, field_name), field_name)
        _trimmed_text(self.display_name, "display_name")
        _absolute_path(self.path, "path")
        _exact_bool(self.is_dirty, "is_dirty")
        _semantic_sha256(self.semantic_sha256)
        _exact_bool(self.has_attention, "has_attention")
        if not isinstance(self.allowed, tuple):
            raise TypeError("allowed must be a tuple")
        if not all(isinstance(value, ExitTabDecision) for value in self.allowed):
            raise TypeError("allowed must contain only ExitTabDecision values")
        if self.lifecycle_dependency is not None and not isinstance(
            self.lifecycle_dependency, ExitLifecycleDependencyObservation
        ):
            raise TypeError(
                "lifecycle_dependency must be an "
                "ExitLifecycleDependencyObservation or None"
            )
        expected_allowed = (
            ()
            if self.lifecycle_dependency is not None or not self.is_dirty
            else (ExitTabDecision.SAVE, ExitTabDecision.DISCARD)
        )
        if self.allowed != expected_allowed:
            raise ValueError("allowed does not match tab dirty/dependency state")
        if not isinstance(self.tasks, tuple):
            raise TypeError("tasks must be a tuple")
        if not all(isinstance(task, ExitTaskObservation) for task in self.tasks):
            raise TypeError("tasks must contain only ExitTaskObservation values")
        task_ids = tuple(task.task_observation_id for task in self.tasks)
        if len(set(task_ids)) != len(task_ids):
            raise ValueError("task_observation_id must be unique within a tab")


@dataclass(frozen=True, slots=True)
class ExitAggregateDecision:
    decision_id: EntityId
    operation_id: EntityId
    workspace_id: EntityId
    tabs: tuple[ExitTabObservation, ...]

    def __post_init__(self) -> None:
        for field_name in ("decision_id", "operation_id", "workspace_id"):
            _workspace_lifecycle_identity(getattr(self, field_name), field_name)
        if not isinstance(self.tabs, tuple):
            raise TypeError("tabs must be a tuple")
        if not self.tabs:
            raise ValueError("tabs must not be empty")
        if not all(isinstance(tab, ExitTabObservation) for tab in self.tabs):
            raise TypeError("tabs must contain only ExitTabObservation values")
        if not any(
            tab.is_dirty or tab.lifecycle_dependency is not None or tab.tasks
            for tab in self.tabs
        ):
            raise ValueError(
                "decision requires a dirty tab, lifecycle dependency, or task"
            )
        if any(
            tab.lifecycle_dependency is not None
            and tab.lifecycle_dependency.owner_operation_id == self.operation_id
            for tab in self.tabs
        ):
            raise ValueError(
                "lifecycle dependency owner cannot be the Exit operation"
            )
        for field_name in ("tab_id", "session_id", "runtime_id"):
            values = tuple(getattr(tab, field_name) for tab in self.tabs)
            if len(set(values)) != len(values):
                raise ValueError(f"{field_name} must be unique across decision tabs")
        task_ids = tuple(
            task.task_observation_id for tab in self.tabs for task in tab.tasks
        )
        if len(set(task_ids)) != len(task_ids):
            raise ValueError(
                "task_observation_id must be unique across the decision"
            )


@dataclass(frozen=True, slots=True)
class ExitTabPlanItem:
    tab_id: EntityId
    session_id: EntityId
    decision: ExitTabDecision

    def __post_init__(self) -> None:
        _workspace_lifecycle_identity(self.tab_id, "tab_id")
        _workspace_lifecycle_identity(self.session_id, "session_id")
        if not isinstance(self.decision, ExitTabDecision):
            raise TypeError("decision must be an ExitTabDecision")


@dataclass(frozen=True, slots=True)
class ExitLifecycleDependencyPlanItem:
    tab_id: EntityId
    session_id: EntityId
    owner_operation_id: EntityId
    action: ExitLifecycleDependencyAction

    def __post_init__(self) -> None:
        for field_name in ("tab_id", "session_id", "owner_operation_id"):
            _workspace_lifecycle_identity(getattr(self, field_name), field_name)
        if not isinstance(self.action, ExitLifecycleDependencyAction):
            raise TypeError("action must be an ExitLifecycleDependencyAction")
        if self.action is not ExitLifecycleDependencyAction.WAIT:
            raise ValueError("lifecycle dependency action must be WAIT")


@dataclass(frozen=True, slots=True)
class ExitTaskPlanItem:
    tab_id: EntityId
    runtime_id: EntityId
    task_observation_id: EntityId
    action: ExitTaskAction

    def __post_init__(self) -> None:
        for field_name in ("tab_id", "runtime_id", "task_observation_id"):
            _workspace_lifecycle_identity(getattr(self, field_name), field_name)
        if not isinstance(self.action, ExitTaskAction):
            raise TypeError("action must be an ExitTaskAction")


@dataclass(frozen=True, slots=True)
class ExitWorkspacePlan:
    workspace_id: EntityId
    operation_id: EntityId
    decision_id: EntityId
    tab_items: tuple[ExitTabPlanItem, ...]
    lifecycle_items: tuple[ExitLifecycleDependencyPlanItem, ...]
    task_items: tuple[ExitTaskPlanItem, ...]

    def __post_init__(self) -> None:
        for field_name in ("workspace_id", "operation_id", "decision_id"):
            _workspace_lifecycle_identity(getattr(self, field_name), field_name)
        _validate_exit_plan_items(
            self.tab_items,
            "tab_items",
            ExitTabPlanItem,
            lambda item: item.tab_id,
        )
        _validate_exit_plan_items(
            self.lifecycle_items,
            "lifecycle_items",
            ExitLifecycleDependencyPlanItem,
            lambda item: item.tab_id,
        )
        _validate_exit_plan_items(
            self.task_items,
            "task_items",
            ExitTaskPlanItem,
            lambda item: item.task_observation_id,
        )


@dataclass(frozen=True, slots=True)
class WorkspaceLifecycleContinuation:
    continuation_id: EntityId
    kind: WorkspaceLifecycleContinuationKind
    operation_id: EntityId
    decision_id: EntityId
    workspace_id: EntityId | None = None
    tab_id: EntityId | None = None
    session_id: EntityId | None = None
    expected_tab_revision: int | None = None
    expected_session_revision: int | None = None
    runtime_id: EntityId | None = None
    expected_runtime_revision: int | None = None
    expected_runtime_generation: int | None = None

    def __post_init__(self) -> None:
        for field_name in ("continuation_id", "operation_id", "decision_id"):
            _workspace_lifecycle_identity(getattr(self, field_name), field_name)
        if not isinstance(self.kind, WorkspaceLifecycleContinuationKind):
            raise TypeError("kind must be a WorkspaceLifecycleContinuationKind")
        tab_correlation = (
            self.tab_id,
            self.session_id,
            self.expected_tab_revision,
            self.expected_session_revision,
            self.runtime_id,
            self.expected_runtime_revision,
            self.expected_runtime_generation,
        )
        if self.kind is WorkspaceLifecycleContinuationKind.EXIT_APPLICATION:
            if self.workspace_id is None:
                raise ValueError("workspace_id is required for Exit continuation")
            _workspace_lifecycle_identity(self.workspace_id, "workspace_id")
            if any(value is not None for value in tab_correlation):
                raise ValueError(
                    "EXIT_APPLICATION cannot carry tab or runtime correlation"
                )
            return
        if self.workspace_id is not None:
            raise ValueError("non-Exit continuation cannot carry workspace_id")
        if self.kind is WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION:
            if any(value is not None for value in tab_correlation):
                raise ValueError(
                    "LEGACY_MIGRATION cannot carry tab or runtime correlation"
                )
            return
        for field_name in ("tab_id", "session_id", "runtime_id"):
            value = getattr(self, field_name)
            if value is None:
                raise ValueError(f"{field_name} is required for close continuation")
            _workspace_lifecycle_identity(value, field_name)
        for field_name in (
            "expected_tab_revision",
            "expected_session_revision",
            "expected_runtime_revision",
            "expected_runtime_generation",
        ):
            value = getattr(self, field_name)
            if value is None:
                raise ValueError(f"{field_name} is required for close continuation")
            _revision(value, field_name)


@dataclass(frozen=True, slots=True)
class ExitLifecycleDelivery:
    workspace_id: EntityId
    operation_id: EntityId
    result_status: WorkspaceLifecycleResultStatus
    pending_kind: WorkspaceLifecyclePendingKind | None
    decision: ExitAggregateDecision | None = None
    continuation: WorkspaceLifecycleContinuation | None = None
    continuation_claimed: bool = False

    def __post_init__(self) -> None:
        _workspace_lifecycle_identity(self.workspace_id, "workspace_id")
        _workspace_lifecycle_identity(self.operation_id, "operation_id")
        if not isinstance(self.result_status, WorkspaceLifecycleResultStatus):
            raise TypeError("result_status must be a WorkspaceLifecycleResultStatus")
        if self.pending_kind is not None and not isinstance(
            self.pending_kind, WorkspaceLifecyclePendingKind
        ):
            raise TypeError("pending_kind must be a WorkspaceLifecyclePendingKind or None")
        if self.decision is not None and not isinstance(
            self.decision, ExitAggregateDecision
        ):
            raise TypeError("decision must be an ExitAggregateDecision or None")
        if self.continuation is not None and not isinstance(
            self.continuation, WorkspaceLifecycleContinuation
        ):
            raise TypeError(
                "continuation must be a WorkspaceLifecycleContinuation or None"
            )
        if not isinstance(self.continuation_claimed, bool):
            raise TypeError("continuation_claimed must be bool")
        if self.result_status is WorkspaceLifecycleResultStatus.COMMITTED:
            if any(
                value is not None
                for value in (self.pending_kind, self.decision, self.continuation)
            ) or self.continuation_claimed:
                raise ValueError("terminal Exit delivery cannot carry pending payload")
            return
        if self.result_status is not WorkspaceLifecycleResultStatus.PENDING:
            raise ValueError("Exit delivery only supports PENDING or COMMITTED")
        if self.pending_kind is None:
            raise ValueError("PENDING Exit delivery requires pending_kind")
        if self.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED:
            if self.decision is None or self.continuation is None:
                raise ValueError("Exit decision delivery requires decision and continuation")
            if self.continuation_claimed:
                raise ValueError("Exit decision continuation cannot be claimed")
        elif self.pending_kind is WorkspaceLifecyclePendingKind.EXIT_EXECUTION:
            if (
                self.decision is not None
                or self.continuation is None
                or self.continuation_claimed
            ):
                raise ValueError(
                    "Exit execution delivery requires one AVAILABLE continuation"
                )
        else:
            if self.decision is not None:
                raise ValueError("Exit child-terminal delivery cannot carry decision")
            if self.continuation_claimed and self.continuation is not None:
                raise ValueError("claimed Exit continuation identity must be hidden")
        if self.decision is not None and (
            self.decision.workspace_id != self.workspace_id
            or self.decision.operation_id != self.operation_id
        ):
            raise ValueError("Exit decision correlation is inconsistent")
        if self.continuation is not None:
            if (
                self.continuation.kind
                is not WorkspaceLifecycleContinuationKind.EXIT_APPLICATION
                or self.continuation.workspace_id != self.workspace_id
                or self.continuation.operation_id != self.operation_id
            ):
                raise ValueError("Exit continuation correlation is inconsistent")
            if (
                self.decision is not None
                and self.continuation.decision_id != self.decision.decision_id
            ):
                raise ValueError("Exit continuation must match its decision")


@dataclass(frozen=True, slots=True)
class ContinueWorkspaceLifecycleRequest:
    continuation: WorkspaceLifecycleContinuation
    migration_intent: ProjectMigrationIntent | None = None
    dirty_decision: ExitTabDecision | None = None
    task_action: CloseTaskAction | None = None
    exit_plan: ExitWorkspacePlan | None = None
    cancel: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.continuation, WorkspaceLifecycleContinuation):
            raise TypeError("continuation must be a WorkspaceLifecycleContinuation")
        if self.migration_intent is not None and not isinstance(
            self.migration_intent, ProjectMigrationIntent
        ):
            raise TypeError("migration_intent must be a ProjectMigrationIntent or None")
        if self.dirty_decision is not None and not isinstance(
            self.dirty_decision, ExitTabDecision
        ):
            raise TypeError("dirty_decision must be an ExitTabDecision or None")
        if self.task_action is not None and not isinstance(
            self.task_action, CloseTaskAction
        ):
            raise TypeError("task_action must be a CloseTaskAction or None")
        if self.exit_plan is not None and not isinstance(
            self.exit_plan, ExitWorkspacePlan
        ):
            raise TypeError("exit_plan must be an ExitWorkspacePlan or None")
        if not isinstance(self.cancel, bool):
            raise TypeError("cancel must be bool")
        payloads = (
            self.migration_intent,
            self.dirty_decision,
            self.task_action,
            self.exit_plan,
        )
        payload_count = sum(value is not None for value in payloads)
        if self.cancel:
            if payload_count:
                raise ValueError("cancel request cannot carry a resume payload")
            return
        if payload_count != 1:
            raise ValueError("resume request must carry exactly one payload")
        kind = self.continuation.kind
        if (
            kind is WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION
            and self.migration_intent is None
        ) or (
            kind is WorkspaceLifecycleContinuationKind.CLOSE_DIRTY
            and self.dirty_decision is None
        ) or (
            kind is WorkspaceLifecycleContinuationKind.CLOSE_TASK
            and self.task_action is None
        ) or (
            kind is WorkspaceLifecycleContinuationKind.EXIT_APPLICATION
            and self.exit_plan is None
        ):
            raise ValueError("resume payload must match continuation kind")


@dataclass(frozen=True, slots=True)
class NewWorkspaceProjectRequest:
    project_name: str
    sequence_name: str
    timeline_name: str
    target: Path
    replace_existing: bool
    program_settings: ProgramSettings
    expected_workspace_revision: int

    def __post_init__(self) -> None:
        for field_name in ("project_name", "sequence_name", "timeline_name"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value or value != value.strip():
                raise ValueError(f"{field_name} must be non-empty and trimmed")
        _validate_target(self.target)
        if not isinstance(self.replace_existing, bool):
            raise TypeError("replace_existing must be bool")
        if not isinstance(self.program_settings, ProgramSettings):
            raise TypeError("program_settings must be a ProgramSettings")
        _revision(self.expected_workspace_revision, "expected_workspace_revision")


@dataclass(frozen=True, slots=True)
class OpenWorkspaceProjectRequest:
    path: Path
    expected_workspace_revision: int


@dataclass(frozen=True, slots=True)
class OpenRecentProjectRequest:
    path: Path
    expected_workspace_revision: int


@dataclass(frozen=True, slots=True)
class SaveWorkspaceProjectRequest:
    tab_id: EntityId
    session_id: EntityId
    expected_tab_revision: int
    expected_session_revision: int
    expected_project_revision: int


@dataclass(frozen=True, slots=True)
class SaveWorkspaceProjectAsRequest:
    tab_id: EntityId
    session_id: EntityId
    target: Path
    replace_existing: bool
    expected_tab_revision: int
    expected_session_revision: int
    expected_project_revision: int


@dataclass(frozen=True, slots=True)
class SwitchCurrentTabRequest:
    tab_id: EntityId
    expected_workspace_revision: int


@dataclass(frozen=True, slots=True)
class ReorderProjectTabsRequest:
    tab_ids: tuple[EntityId, ...]
    expected_workspace_revision: int


@dataclass(frozen=True, slots=True)
class CloseProjectTabRequest:
    tab_id: EntityId
    session_id: EntityId
    expected_workspace_revision: int
    expected_tab_revision: int
    expected_session_revision: int
    expected_runtime_id: EntityId
    expected_runtime_revision: int
    expected_runtime_generation: int


@dataclass(frozen=True, slots=True)
class ExitWorkspaceRequest:
    expected_workspace_revision: int


WorkspaceLifecycleDecision = (
    LegacyMigrationDecision
    | CloseDirtyDecision
    | CloseTaskDecision
    | ExitAggregateDecision
)


@dataclass(frozen=True, slots=True)
class WorkspaceLifecycleResult:
    status: WorkspaceLifecycleResultStatus
    operation_id: EntityId | None
    workspace_state: WorkspaceState
    pending_kind: WorkspaceLifecyclePendingKind | None = None
    project_session_result: ProjectSessionOperationResult | None = None
    decision: WorkspaceLifecycleDecision | None = None
    continuation: WorkspaceLifecycleContinuation | None = None
    error: (
        WorkspaceOperationError
        | ProjectSessionError
        | ProjectStorageError
        | ProjectFormatError
        | ProjectMigrationError
        | None
    ) = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, WorkspaceLifecycleResultStatus):
            raise TypeError("status must be a WorkspaceLifecycleResultStatus")
        if self.operation_id is not None:
            if not isinstance(self.operation_id, str):
                raise TypeError("operation_id must be a string or None")
            if not self.operation_id.strip():
                raise ValueError("operation_id must be a non-empty identity")
        if not isinstance(self.workspace_state, WorkspaceState):
            raise TypeError("workspace_state must be a WorkspaceState")
        if self.pending_kind is not None and not isinstance(
            self.pending_kind, WorkspaceLifecyclePendingKind
        ):
            raise TypeError(
                "pending_kind must be a WorkspaceLifecyclePendingKind or None"
            )
        if self.project_session_result is not None and not isinstance(
            self.project_session_result, ProjectSessionOperationResult
        ):
            raise TypeError(
                "project_session_result must be a ProjectSessionOperationResult or None"
            )
        if self.decision is not None and not isinstance(
            self.decision, _WORKSPACE_LIFECYCLE_DECISION_TYPES
        ):
            raise TypeError("decision is not a supported Workspace lifecycle decision")
        if self.continuation is not None and not isinstance(
            self.continuation, WorkspaceLifecycleContinuation
        ):
            raise TypeError(
                "continuation must be a WorkspaceLifecycleContinuation or None"
            )
        if self.error is not None and not isinstance(
            self.error, _WORKSPACE_LIFECYCLE_ERROR_TYPES
        ):
            raise TypeError("error is not a supported Workspace lifecycle error")

        if self.status is WorkspaceLifecycleResultStatus.PENDING:
            self._validate_pending()
            self._validate_exit_delivery_match()
            return
        if self.pending_kind is not None:
            raise ValueError("non-PENDING result cannot carry pending_kind")
        if self.status is WorkspaceLifecycleResultStatus.NO_OP:
            if self.operation_id is not None:
                raise ValueError("NO_OP cannot carry operation_id")
            if any(
                value is not None
                for value in (self.decision, self.continuation, self.error)
            ):
                raise ValueError("NO_OP cannot carry decision, continuation, or error")
            if self.project_session_result is not None and (
                self.project_session_result.status
                is not ProjectSessionOperationStatus.NO_OP
                or self.project_session_result.operation_id is not None
            ):
                raise ValueError(
                    "NO_OP project_session_result must be NO_OP without operation_id"
                )
            return
        if self.status in (
            WorkspaceLifecycleResultStatus.COMMITTED,
            WorkspaceLifecycleResultStatus.CANCELLED,
        ):
            if any(
                value is not None
                for value in (self.decision, self.continuation, self.error)
            ):
                raise ValueError(
                    "COMMITTED/CANCELLED cannot carry decision, continuation, or error"
                )
            if self.status is WorkspaceLifecycleResultStatus.COMMITTED:
                self._validate_exit_delivery_match()
            return
        if self.decision is not None or self.continuation is not None:
            raise ValueError("REJECTED cannot carry decision or continuation")
        if self.error is None:
            raise ValueError("REJECTED requires a typed error")

    def _validate_pending(self) -> None:
        if self.operation_id is None:
            raise ValueError("PENDING requires operation_id")
        if self.pending_kind is None:
            raise ValueError("PENDING requires pending_kind")
        if self.pending_kind is WorkspaceLifecyclePendingKind.EXIT_EXECUTION:
            raise ValueError("EXIT_EXECUTION is delivery-only progress")
        if self.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL:
            if any(
                value is not None
                for value in (
                    self.decision,
                    self.project_session_result,
                    self.error,
                )
            ):
                raise ValueError(
                    "CHILD_TERMINAL cannot carry decision, inner result, or error"
                )
            if self.continuation is not None:
                if (
                    self.continuation.kind
                    is not WorkspaceLifecycleContinuationKind.EXIT_APPLICATION
                ):
                    raise ValueError(
                        "only Exit CHILD_TERMINAL can carry a continuation"
                    )
                if self.continuation.operation_id != self.operation_id:
                    raise ValueError(
                        "continuation operation_id must match result operation_id"
                    )
                if self.continuation.workspace_id != self.workspace_state.workspace_id:
                    raise ValueError(
                        "Exit continuation workspace_id must match Workspace state"
                    )
            return
        if self.decision is None or self.continuation is None:
            raise ValueError(
                "DECISION_REQUIRED requires decision and continuation"
            )
        if self.decision.operation_id != self.operation_id:
            raise ValueError("decision operation_id must match result operation_id")
        if self.continuation.operation_id != self.operation_id:
            raise ValueError(
                "continuation operation_id must match result operation_id"
            )
        if self.continuation.decision_id != self.decision.decision_id:
            raise ValueError("continuation decision_id must match decision")
        if isinstance(self.decision, LegacyMigrationDecision):
            expected_kind = WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION
        elif isinstance(self.decision, CloseDirtyDecision):
            expected_kind = WorkspaceLifecycleContinuationKind.CLOSE_DIRTY
        elif isinstance(self.decision, CloseTaskDecision):
            expected_kind = WorkspaceLifecycleContinuationKind.CLOSE_TASK
        else:
            expected_kind = WorkspaceLifecycleContinuationKind.EXIT_APPLICATION
        if self.continuation.kind is not expected_kind:
            raise ValueError("continuation kind must match decision family")
        if isinstance(self.decision, ExitAggregateDecision):
            if self.decision.workspace_id != self.workspace_state.workspace_id:
                raise ValueError(
                    "Exit decision workspace_id must match Workspace state"
                )
            if self.continuation.workspace_id != self.decision.workspace_id:
                raise ValueError(
                    "Exit continuation workspace_id must match decision"
                )
            if self.error is None:
                if self.project_session_result is not None:
                    raise ValueError(
                        "ordinary Exit decision cannot carry an inner result"
                    )
                return
            if self.project_session_result is not None and (
                self.project_session_result.status
                is not ProjectSessionOperationStatus.REJECTED
                or self.project_session_result.error != self.error
            ):
                raise ValueError(
                    "Exit failure inner result must be the same rejected error"
                )
            return
        if self.project_session_result is not None or self.error is not None:
            raise ValueError(
                "ordinary DECISION_REQUIRED cannot carry inner result or error"
            )

    def _validate_exit_delivery_match(self) -> None:
        delivery = self.workspace_state.exit_delivery
        if delivery is None or delivery.operation_id != self.operation_id:
            return
        if (
            self.status is not delivery.result_status
            or self.pending_kind is not delivery.pending_kind
            or self.decision != delivery.decision
            or self.continuation != delivery.continuation
        ):
            raise ValueError("Exit result must match its Workspace delivery")


_WORKSPACE_LIFECYCLE_DECISION_TYPES = (
    LegacyMigrationDecision,
    CloseDirtyDecision,
    CloseTaskDecision,
    ExitAggregateDecision,
)
_WORKSPACE_LIFECYCLE_ERROR_TYPES = (
    WorkspaceOperationError,
    ProjectSessionError,
    ProjectStorageError,
    ProjectFormatError,
    ProjectMigrationError,
)


@dataclass(slots=True)
class _Tab:
    tab_id: EntityId
    session: ProjectSession
    runtime_id: EntityId
    runtime_generation: int
    runtime_revision: int
    tab_revision: int
    identity: _ProjectPathIdentity
    projected_project_revision: int = 0
    exit_terminal_observation: _ProjectSessionExitObservation | None = None
    preview_teardown: _PreviewTeardownPort | None = None
    active_task: _ActiveTaskPort | None = None


class _PreviewTeardownPort(Protocol):
    """Private exact-runtime hook used before a tab becomes terminal."""

    def teardown_preview(self) -> None: ...


class _ActiveTaskPort(Protocol):
    """Private exact-runtime task observation/action boundary."""

    def observe_exit_task(self) -> ExitTaskObservation | None: ...

    def request_exit_task_action(
        self,
        task_observation_id: EntityId,
        action: ExitTaskAction,
    ) -> None: ...


@dataclass(slots=True)
class _ExportSlotLease:
    lease_id: EntityId
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    job_id: EntityId | None = None


class _PendingLegacyOpenClaimState(Enum):
    AVAILABLE = "available"
    IN_FLIGHT = "in_flight"


@dataclass(slots=True)
class _PendingLegacyOpen:
    operation_id: EntityId
    reservation_id: EntityId
    identity: _ProjectPathIdentity
    source_bytes: bytes
    document: object
    decision: LegacyMigrationDecision
    continuation: WorkspaceLifecycleContinuation
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    claim_state: _PendingLegacyOpenClaimState = (
        _PendingLegacyOpenClaimState.AVAILABLE
    )


class _PendingCloseClaimState(Enum):
    AVAILABLE = "available"
    IN_FLIGHT = "in_flight"


@dataclass(frozen=True, slots=True)
class _PreparedClosePublication:
    session: _PreparedCloseSave
    storage: _PreparedProjectPublicationPlan


@dataclass(frozen=True, slots=True)
class _CleanCloseAcceptance:
    operation_id: EntityId
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_revision: int
    runtime_generation: int
    path: Path
    semantic_sha256: str


@dataclass(frozen=True, slots=True)
class _CloseFailureCommit:
    session: ProjectSession
    completion: _CompletedCloseState
    workspace_state: WorkspaceState
    error: ProjectSessionError | ProjectStorageError


@dataclass(slots=True)
class _PendingClose:
    request: CloseProjectTabRequest
    decision: CloseDirtyDecision
    continuation: WorkspaceLifecycleContinuation
    prepared: _PreparedClose
    publication: _PreparedClosePublication | None = None
    claim_state: _PendingCloseClaimState = _PendingCloseClaimState.AVAILABLE


@dataclass(slots=True)
class _PendingTaskClose:
    decision: CloseTaskDecision
    continuation: WorkspaceLifecycleContinuation
    prepared: _PreparedClose
    port: _ActiveTaskPort
    task: ExitTaskObservation
    claim_state: _PendingCloseClaimState = _PendingCloseClaimState.AVAILABLE
    accepted: _CompletedCloseState | None = None
    clean: _CleanCloseAcceptance | None = None
    accepted_tab_revision: int | None = None
    terminal_in_flight: bool = False


@dataclass(slots=True)
class _CloseTeardownProgress:
    operation_id: EntityId
    tab: _Tab
    session_id: EntityId
    runtime_id: EntityId
    runtime_revision: int
    runtime_generation: int
    path: Path
    semantic_sha256: str
    accepted: _CompletedCloseState
    accepted_tab_revision: int
    preview_completed: bool = False


@dataclass(frozen=True, slots=True)
class _LifecycleOperationCorrelation:
    operation_id: EntityId
    operation_kind: WorkspaceOperationKind
    tab_id: EntityId
    session_id: EntityId


class _PendingExitClaimState(Enum):
    AVAILABLE = "available"
    CLAIMED = "claimed"
    CONSUMED = "consumed"


@dataclass(frozen=True, slots=True)
class _FrozenExitTabOwner:
    tab: _Tab
    session: ProjectSession
    observation: ExitTabObservation


@dataclass(frozen=True, slots=True)
class _ExitAggregateEvidence:
    _owner_token: object
    decision: ExitAggregateDecision
    frozen_tabs: tuple[_FrozenExitTabOwner, ...]


_EXIT_AGGREGATE_EVIDENCE_TOKEN = object()


@dataclass(frozen=True, slots=True)
class _ClaimedExitPlan:
    decision: ExitAggregateDecision
    plan_continuation: WorkspaceLifecycleContinuation
    execution_continuation: WorkspaceLifecycleContinuation
    plan: ExitWorkspacePlan
    completion: _ExitPlanCompletion


@dataclass(slots=True)
class _ExitPlanCompletion:
    result: WorkspaceLifecycleResult | None = None


@dataclass(slots=True)
class _ExitProgressJournal:
    operation_id: EntityId
    completed_save_tab_ids: set[EntityId]
    discard_tab_ids: set[EntityId]
    result_status: WorkspaceLifecycleResultStatus
    pending_kind: WorkspaceLifecyclePendingKind | None
    operation_phase: WorkspaceOperationPhase | None
    decision: ExitAggregateDecision | None
    continuation: WorkspaceLifecycleContinuation | None
    continuation_claimed: bool = False
    current_save_operation_id: EntityId | None = None
    current_save_tab_id: EntityId | None = None
    completion: _ExitPlanCompletion | None = None
    planned_save_tab_ids: set[EntityId] = field(default_factory=set)
    deferred_dependency_operation_ids: set[EntityId] = field(default_factory=set)
    child_teardown: dict[EntityId, _ExitChildTeardownProgress] = field(
        default_factory=dict
    )
    quarantined: bool = False


@dataclass(slots=True)
class _ExitChildTeardownProgress:
    tab: _Tab
    prepared: _PreparedClose
    accepted: bool = False
    preview_completed: bool = False


@dataclass(slots=True)
class _PendingExit:
    decision: ExitAggregateDecision
    continuation: WorkspaceLifecycleContinuation
    frozen_tabs: tuple[_FrozenExitTabOwner, ...]
    claim_state: _PendingExitClaimState = _PendingExitClaimState.AVAILABLE
    claimed: _ClaimedExitPlan | None = None
    return_only: bool = False


class WorkspaceInvariantError(RuntimeError):
    pass


class Workspace:
    """Application owner for Project tabs, paths and lifecycle transactions."""

    def __init__(
        self,
        *,
        _storage: _PreparedProjectPublicationPort | None = None,
        _identity_port: _ProjectPathIdentityPort | None = None,
        _identity_factory: Callable[[str], EntityId] | None = None,
    ) -> None:
        self._lock = RLock()
        self._workspace_id = _new_id("workspace")
        self._revision = 0
        self._status = WorkspaceStatus.ACTIVE
        self._tabs: list[_Tab] = []
        self._current_tab_id: EntityId | None = None
        self._reservations: dict[EntityId, _ProjectPathIdentity] = {}
        self._pending_legacy: dict[EntityId, _PendingLegacyOpen] = {}
        self._pending_close: dict[EntityId, _PendingClose] = {}
        self._pending_task_close: dict[EntityId, _PendingTaskClose] = {}
        self._close_teardown: dict[EntityId, _CloseTeardownProgress] = {}
        self._pending_exit: dict[EntityId, _PendingExit] = {}
        self._exit_journal: _ExitProgressJournal | None = None
        self._lifecycle_operations: dict[
            EntityId, _LifecycleOperationCorrelation
        ] = {}
        self._quarantined: dict[EntityId, object] = {}
        self._operation_error: WorkspaceOperationError | None = None
        self._export_slot_lease: _ExportSlotLease | None = None
        self._identity_port = _identity_port or _StandardLibraryProjectPathIdentityPort()
        self._storage = _storage or _StandardLibraryPreparedProjectStorage(
            identity_port=self._identity_port
        )
        self._identity_factory = _identity_factory or _new_id

    def observe(self) -> WorkspaceState:
        with self._lock:
            return self._observe_locked()

    def get_project_session(
        self, *, tab_id: EntityId, session_id: EntityId
    ) -> ProjectSession:
        with self._lock:
            tab = self._tab(tab_id)
            if tab.session.session_id != session_id:
                raise self._operation_error_value(
                    WorkspaceOperationErrorCode.OPERATION_STALE,
                    "ProjectSession identity is stale",
                    WorkspaceOperationPhase.PREPARING,
                    tab_id=tab_id,
                    session_id=session_id,
                )
            return tab.session

    def _bind_preview_teardown(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        port: _PreviewTeardownPort,
    ) -> None:
        with self._lock:
            tab = self._tab(tab_id)
            if (
                tab.session.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
            ):
                raise self._operation_error_value(
                    WorkspaceOperationErrorCode.OPERATION_STALE,
                    "Preview teardown binding is stale",
                    WorkspaceOperationPhase.PREPARING,
                    tab_id=tab_id,
                    session_id=session_id,
                    runtime_id=runtime_id,
                )
            if tab.preview_teardown is not None and tab.preview_teardown is not port:
                raise WorkspaceInvariantError(
                    "Project tab already has a Preview teardown owner"
                )
            tab.preview_teardown = port

    def _bind_active_task(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        port: _ActiveTaskPort,
    ) -> None:
        with self._lock:
            tab = self._tab(tab_id)
            if (
                tab.session.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
            ):
                raise self._operation_error_value(
                    WorkspaceOperationErrorCode.OPERATION_STALE,
                    "Active-task binding is stale",
                    WorkspaceOperationPhase.PREPARING,
                    tab_id=tab_id,
                    session_id=session_id,
                    runtime_id=runtime_id,
                )
            if tab.active_task is not None and tab.active_task is not port:
                raise WorkspaceInvariantError(
                    "Project tab already has an active-task owner"
                )
            tab.active_task = port

    def _acquire_export_slot(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        expected_tab_revision: int,
        expected_session_revision: int,
        expected_project_revision: int,
    ) -> EntityId:
        with self._lock:
            tab = self._tab(tab_id)
            observation = self._tab_exit_observation_locked(tab)
            self._sync_tab_projection_revision_locked(tab, observation)
            if (
                self._status is not WorkspaceStatus.ACTIVE
                or self._current_tab_id != tab_id
                or tab.session.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
                or tab.tab_revision != expected_tab_revision
                or observation.session_revision != expected_session_revision
                or observation.project_revision != expected_project_revision
                or observation.status is not ProjectSessionStatus.READY
            ):
                raise self._operation_error_value(
                    WorkspaceOperationErrorCode.OPERATION_STALE,
                    "Export slot origin is stale",
                    WorkspaceOperationPhase.PREPARING,
                    tab_id=tab_id,
                    session_id=session_id,
                    runtime_id=runtime_id,
                )
            if self._export_slot_lease is not None:
                raise self._operation_error_value(
                    WorkspaceOperationErrorCode.EXPORT_SLOT_OCCUPIED,
                    "The application Export slot is occupied",
                    WorkspaceOperationPhase.PREPARING,
                    tab_id=tab_id,
                    session_id=session_id,
                    runtime_id=runtime_id,
                )
            lease_id = self._identity_factory("export-lease")
            self._export_slot_lease = _ExportSlotLease(
                lease_id,
                tab_id,
                session_id,
                runtime_id,
                runtime_generation,
            )
            self._revision += 1
            return lease_id

    def _bind_export_slot_job(
        self,
        *,
        lease_id: EntityId,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        job_id: EntityId,
    ) -> None:
        with self._lock:
            lease = self._export_slot_lease
            if (
                lease is None
                or lease.lease_id != lease_id
                or lease.tab_id != tab_id
                or lease.session_id != session_id
                or lease.runtime_id != runtime_id
                or lease.runtime_generation != runtime_generation
                or lease.job_id is not None
            ):
                raise WorkspaceInvariantError(
                    "Export launch lost its exact admission lease"
                )
            if not isinstance(job_id, str) or not job_id.strip():
                raise ValueError("job_id must be a non-empty identity")
            lease.job_id = job_id
            self._revision += 1

    def _release_unbound_export_slot(
        self,
        *,
        lease_id: EntityId,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> None:
        with self._lock:
            lease = self._export_slot_lease
            if (
                lease is None
                or lease.lease_id != lease_id
                or lease.tab_id != tab_id
                or lease.session_id != session_id
                or lease.runtime_id != runtime_id
                or lease.runtime_generation != runtime_generation
                or lease.job_id is not None
            ):
                raise WorkspaceInvariantError(
                    "Uncommitted Export lease release is inconsistent"
                )
            self._export_slot_lease = None
            self._revision += 1

    def _release_export_slot_terminal(
        self,
        *,
        lease_id: EntityId,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        job_id: EntityId,
    ) -> bool:
        with self._lock:
            lease = self._export_slot_lease
            if (
                lease is None
                or lease.lease_id != lease_id
                or lease.tab_id != tab_id
                or lease.session_id != session_id
                or lease.runtime_id != runtime_id
                or lease.runtime_generation != runtime_generation
                or lease.job_id != job_id
            ):
                return False
            self._export_slot_lease = None
            self._revision += 1
            return True

    def _accept_active_task_terminal(
        self,
        port: _ActiveTaskPort,
    ) -> WorkspaceLifecycleResult | None:
        with self._lock:
            tab = next(
                (item for item in self._tabs if item.active_task is port),
                None,
            )
            if tab is None or port.observe_exit_task() is not None:
                return None
            close_entry = next(
                (
                    (token, pending)
                    for token, pending in self._pending_task_close.items()
                    if pending.port is port and not pending.terminal_in_flight
                ),
                None,
            )
            if close_entry is None:
                close_payload = None
            else:
                token, pending = close_entry
                pending.terminal_in_flight = True
                if pending.accepted is None:
                    session = self._tab_exit_observation_locked(tab)
                    if (
                        session.status is not ProjectSessionStatus.CLOSE_PREPARING
                        or session.operation_id != pending.decision.operation_id
                    ):
                        raise WorkspaceInvariantError(
                            "Terminal Close task lost its prepared session"
                        )
                    tab.runtime_generation += 1
                    tab.runtime_revision += 1
                    accepted = tab.session._begin_close_state(pending.prepared)
                    accepted_state = (
                        accepted.state
                        if isinstance(accepted, _CompletedCloseState)
                        else None
                    )
                    if (
                        not isinstance(accepted, _CompletedCloseState)
                        or accepted.status
                        is not ProjectSessionOperationStatus.COMMITTED
                        or accepted_state is None
                        or accepted_state.status is not ProjectSessionStatus.CLOSING
                    ):
                        raise WorkspaceInvariantError(
                            "Terminal task Close acceptance is invalid"
                        )
                    tab.tab_revision += 1
                    pending.accepted = accepted
                    pending.clean = _CleanCloseAcceptance(
                        pending.decision.operation_id,
                        tab.tab_id,
                        tab.session.session_id,
                        tab.runtime_id,
                        tab.runtime_revision,
                        tab.runtime_generation,
                        accepted_state.path,
                        accepted_state.semantic_snapshot.sha256,
                    )
                    pending.accepted_tab_revision = tab.tab_revision
                    self._revision += 1
                accepted = pending.accepted
                clean = pending.clean
                accepted_tab_revision = pending.accepted_tab_revision
                if (
                    accepted is None
                    or clean is None
                    or accepted_tab_revision is None
                ):
                    raise WorkspaceInvariantError(
                        "Terminal Close task lost its accepted evidence"
                    )
                del self._pending_task_close[token]
                close_payload = (
                    token,
                    pending,
                    tab,
                    accepted,
                    clean,
                    accepted_tab_revision,
                )
            exit_operation_id = None
            if close_payload is None:
                if self._status is WorkspaceStatus.EXIT_PREPARING:
                    exit_operation_id = self._advance_waiting_exit_task_locked(
                        tab=tab,
                    )
                elif self._status is WorkspaceStatus.EXITING:
                    journal = self._exit_journal
                    if journal is not None and not journal.quarantined:
                        exit_operation_id = journal.operation_id
        if close_payload is not None:
            token, pending, tab, accepted, clean, accepted_tab_revision = close_payload
            tab.session._resolve_close_completion(accepted)
            try:
                return self._commit_accepted_close(
                    tab=tab,
                    clean=clean,
                    accepted=accepted,
                    accepted_tab_revision=accepted_tab_revision,
                )
            except BaseException:
                with self._lock:
                    if (
                        tab in self._tabs
                        and pending.decision.operation_id
                        not in self._close_teardown
                    ):
                        pending.terminal_in_flight = False
                        self._pending_task_close[token] = pending
                raise
        if exit_operation_id is not None:
            return self._complete_exit(exit_operation_id)
        return None

    def _execute_current_ready_tab(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        callback: Callable[[], object],
    ) -> tuple[bool, object | None]:
        """Run one app-owned exact-tab mutation under the final Workspace gate."""

        with self._lock:
            if self._status is not WorkspaceStatus.ACTIVE:
                return False, None
            try:
                tab = self._tab(tab_id)
            except WorkspaceOperationError:
                return False, None
            if (
                self._current_tab_id != tab_id
                or tab.session.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
                or tab.session._observe_exit().status is not ProjectSessionStatus.READY
            ):
                return False, None
            return True, callback()

    def _advance_runtime_revision(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        expected_runtime_revision: int,
    ) -> int:
        """Commit one exact Project Runtime semantic change.

        Command interaction/selection is owned by the per-tab runtime boundary in
        ``workspace_commands``.  Workspace only owns the runtime identity and its
        monotonic revision.  A runtime-only publication deliberately does not
        advance ``workspace_revision``: background-tab interaction must not stale
        an origin captured for another tab.
        """

        with self._lock:
            tab = self._tab(tab_id)
            if (
                tab.session.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
                or tab.runtime_revision != expected_runtime_revision
            ):
                raise self._operation_error_value(
                    WorkspaceOperationErrorCode.OPERATION_STALE,
                    "Project Runtime interaction observation is stale",
                    WorkspaceOperationPhase.COMMITTING,
                    tab_id=tab_id,
                    session_id=session_id,
                    runtime_id=runtime_id,
                )
            tab.runtime_revision += 1
            return tab.runtime_revision

    def _register_lifecycle_operation_locked(
        self,
        *,
        operation_id: EntityId,
        operation_kind: WorkspaceOperationKind,
        tab: _Tab,
    ) -> None:
        if operation_kind not in {
            WorkspaceOperationKind.SAVE_PROJECT,
            WorkspaceOperationKind.SAVE_PROJECT_AS,
            WorkspaceOperationKind.CLOSE_TAB,
        }:
            raise WorkspaceInvariantError(
                "Unsupported lifecycle operation correlation kind"
            )
        if tab.tab_id in self._lifecycle_operations:
            raise WorkspaceInvariantError(
                "Project tab already has a lifecycle operation correlation"
            )
        self._lifecycle_operations[tab.tab_id] = _LifecycleOperationCorrelation(
            operation_id=operation_id,
            operation_kind=operation_kind,
            tab_id=tab.tab_id,
            session_id=tab.session.session_id,
        )

    def _admit_lifecycle_idle_locked(
        self,
        *,
        tab: _Tab,
        operation_id: EntityId | None,
    ) -> None:
        existing = self._lifecycle_operations.get(tab.tab_id)
        if existing is not None:
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_ACTIVE,
                "Project tab already has an active lifecycle operation",
                WorkspaceOperationPhase.PREPARING,
                operation_id=operation_id,
                tab_id=tab.tab_id,
                session_id=tab.session.session_id,
                details={"owner_operation_id": existing.operation_id},
            )

    def _clear_lifecycle_operation_locked(
        self,
        *,
        operation_id: EntityId,
        tab_id: EntityId,
    ) -> None:
        correlation = self._lifecycle_operations.get(tab_id)
        if correlation is None or correlation.operation_id != operation_id:
            raise WorkspaceInvariantError(
                "Lifecycle operation correlation was lost"
            )
        del self._lifecycle_operations[tab_id]

    def _observe_exit_tabs_locked(
        self,
    ) -> tuple[tuple[ExitTabObservation, ...], tuple[_FrozenExitTabOwner, ...]]:
        observations: list[ExitTabObservation] = []
        frozen: list[_FrozenExitTabOwner] = []
        for tab in self._tabs:
            session = self._tab_exit_observation_locked(tab)
            self._sync_tab_projection_revision_locked(tab, session)
            correlation = self._lifecycle_operations.get(tab.tab_id)
            dependency = self._exit_lifecycle_dependency_locked(
                tab,
                session,
                correlation,
            )
            task = self._active_task_locked(tab)
            observation = ExitTabObservation(
                tab_id=tab.tab_id,
                session_id=session.session_id,
                expected_tab_revision=tab.tab_revision,
                expected_session_revision=session.session_revision,
                runtime_id=tab.runtime_id,
                expected_runtime_revision=tab.runtime_revision,
                expected_runtime_generation=tab.runtime_generation,
                display_name=session.display_name,
                path=session.path,
                is_dirty=session.is_dirty,
                semantic_sha256=session.semantic_sha256,
                has_attention=(
                    session.has_attention
                    or dependency is not None
                    or task is not None
                ),
                allowed=(
                    ()
                    if dependency is not None or not session.is_dirty
                    else (ExitTabDecision.SAVE, ExitTabDecision.DISCARD)
                ),
                lifecycle_dependency=dependency,
                tasks=(() if task is None else (task,)),
            )
            observations.append(observation)
            frozen.append(_FrozenExitTabOwner(tab, tab.session, observation))
        return tuple(observations), tuple(frozen)

    @staticmethod
    def _active_task_locked(tab: _Tab) -> ExitTaskObservation | None:
        port = tab.active_task
        if port is None:
            return None
        task = port.observe_exit_task()
        if task is not None and not isinstance(task, ExitTaskObservation):
            raise WorkspaceInvariantError(
                "Active-task owner returned an invalid observation"
            )
        return task

    def _exit_lifecycle_dependency_locked(
        self,
        tab: _Tab,
        session: _ProjectSessionExitObservation,
        correlation: _LifecycleOperationCorrelation | None,
    ) -> ExitLifecycleDependencyObservation | None:
        active_statuses = {
            ProjectSessionStatus.SAVING,
            ProjectSessionStatus.CLOSE_PREPARING,
            ProjectSessionStatus.CLOSING,
        }
        if session.status not in active_statuses:
            if correlation is not None:
                raise WorkspaceInvariantError(
                    "Lifecycle correlation is awaiting its terminal Workspace commit"
                )
            return None
        if (
            correlation is None
            or correlation.tab_id != tab.tab_id
            or correlation.session_id != session.session_id
            or correlation.operation_id != session.operation_id
        ):
            raise WorkspaceInvariantError(
                "Active ProjectSession lifecycle operation lacks exact correlation"
            )
        if session.status is ProjectSessionStatus.SAVING:
            if correlation.operation_kind not in {
                WorkspaceOperationKind.SAVE_PROJECT,
                WorkspaceOperationKind.SAVE_PROJECT_AS,
            }:
                raise WorkspaceInvariantError(
                    "SAVING ProjectSession has a non-Save correlation"
                )
            display_label = f"Saving {session.display_name}"
            wait_summary = "Wait for the existing Save operation to finish"
        else:
            if correlation.operation_kind is not WorkspaceOperationKind.CLOSE_TAB:
                raise WorkspaceInvariantError(
                    "Closing ProjectSession has a non-Close correlation"
                )
            display_label = f"Closing {session.display_name}"
            wait_summary = "Wait for the existing Close operation to finish"
        return ExitLifecycleDependencyObservation(
            owner_operation_id=correlation.operation_id,
            operation_kind=correlation.operation_kind,
            status=session.status,
            display_label=display_label,
            wait_summary=wait_summary,
            allowed=(ExitLifecycleDependencyAction.WAIT,),
        )

    def _build_exit_aggregate_evidence(
        self,
        *,
        operation_id: EntityId,
    ) -> _ExitAggregateEvidence | None:
        _workspace_lifecycle_identity(operation_id, "operation_id")
        with self._lock:
            observations, frozen = self._observe_exit_tabs_locked()
            if not observations or not any(
                tab.is_dirty
                or tab.lifecycle_dependency is not None
                or tab.tasks
                for tab in observations
            ):
                return None
            decision = ExitAggregateDecision(
                decision_id=self._identity_factory("decision"),
                operation_id=operation_id,
                workspace_id=self._workspace_id,
                tabs=observations,
            )
            return _ExitAggregateEvidence(
                _EXIT_AGGREGATE_EVIDENCE_TOKEN,
                decision,
                frozen,
            )

    def _register_pending_exit(
        self,
        evidence: _ExitAggregateEvidence,
        continuation: WorkspaceLifecycleContinuation,
    ) -> _PendingExit:
        """Register owner-built Exit evidence without observing child owners."""
        if (
            not isinstance(evidence, _ExitAggregateEvidence)
            or evidence._owner_token is not _EXIT_AGGREGATE_EVIDENCE_TOKEN
        ):
            raise TypeError("evidence must be owner-built Exit aggregate evidence")
        if not isinstance(continuation, WorkspaceLifecycleContinuation):
            raise TypeError(
                "continuation must be a WorkspaceLifecycleContinuation"
            )
        with self._lock:
            decision = evidence.decision
            if (
                decision.workspace_id != self._workspace_id
                or continuation.kind
                is not WorkspaceLifecycleContinuationKind.EXIT_APPLICATION
                or continuation.workspace_id != self._workspace_id
                or continuation.operation_id != decision.operation_id
                or continuation.decision_id != decision.decision_id
            ):
                raise WorkspaceInvariantError(
                    "Exit decision and continuation correlation is inconsistent"
                )
            if (
                continuation.continuation_id in self._pending_exit
                or any(
                    pending.decision.operation_id == decision.operation_id
                    or pending.decision.decision_id == decision.decision_id
                    for pending in self._pending_exit.values()
                )
            ):
                raise WorkspaceInvariantError(
                    "Exit operation identities were already registered"
                )
            if len(decision.tabs) != len(self._tabs):
                raise WorkspaceInvariantError(
                    "Exit decision does not contain every Workspace tab"
                )
            observations, current_frozen = self._observe_exit_tabs_locked()
            if observations != decision.tabs or current_frozen != evidence.frozen_tabs:
                raise WorkspaceInvariantError(
                    "Exit aggregate evidence is no longer fresh"
                )
            for tab, frozen in zip(
                self._tabs,
                evidence.frozen_tabs,
                strict=True,
            ):
                observation = frozen.observation
                if (
                    frozen.tab is not tab
                    or frozen.session is not tab.session
                    or tab.tab_id != observation.tab_id
                    or tab.session.session_id != observation.session_id
                    or tab.tab_revision != observation.expected_tab_revision
                    or tab.runtime_id != observation.runtime_id
                    or tab.runtime_revision
                    != observation.expected_runtime_revision
                    or tab.runtime_generation
                    != observation.expected_runtime_generation
                ):
                    raise WorkspaceInvariantError(
                        "Exit decision tab correlation is inconsistent"
                    )
            pending = _PendingExit(
                decision,
                continuation,
                evidence.frozen_tabs,
            )
            self._pending_exit[continuation.continuation_id] = pending
            self._exit_journal = _ExitProgressJournal(
                operation_id=decision.operation_id,
                completed_save_tab_ids=set(),
                discard_tab_ids=set(),
                result_status=WorkspaceLifecycleResultStatus.PENDING,
                pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
                operation_phase=WorkspaceOperationPhase.WAITING_FOR_DECISION,
                decision=decision,
                continuation=continuation,
            )
            self._status = WorkspaceStatus.EXIT_PREPARING
            self._revision += 1
            return pending

    def _claim_pending_exit_plan(
        self,
        continuation: WorkspaceLifecycleContinuation,
        plan: ExitWorkspacePlan,
    ) -> tuple[_ClaimedExitPlan | None, WorkspaceOperationError | None]:
        """Validate and claim an Exit plan without child-owner or I/O calls."""
        if not isinstance(continuation, WorkspaceLifecycleContinuation):
            raise TypeError(
                "continuation must be a WorkspaceLifecycleContinuation"
            )
        if not isinstance(plan, ExitWorkspacePlan):
            raise TypeError("plan must be an ExitWorkspacePlan")
        with self._lock:
            pending = self._pending_exit.get(continuation.continuation_id)
            if pending is None:
                return None, self._exit_plan_stale_error(
                    continuation.operation_id,
                    reason="unknown_continuation",
                )
            if pending.continuation != continuation:
                return None, self._exit_plan_stale_error(
                    pending.decision.operation_id,
                    reason="continuation_mismatch",
                )
            if pending.claim_state is not _PendingExitClaimState.AVAILABLE:
                reason = (
                    "in_flight"
                    if pending.claim_state is _PendingExitClaimState.CLAIMED
                    else "consumed"
                )
                return None, self._exit_plan_stale_error(
                    pending.decision.operation_id,
                    reason=reason,
                )
            pending.claim_state = _PendingExitClaimState.CLAIMED
            if (
                plan.workspace_id != pending.decision.workspace_id
                or plan.operation_id != pending.decision.operation_id
                or plan.decision_id != pending.decision.decision_id
            ):
                pending.claim_state = _PendingExitClaimState.CONSUMED
                self._install_exit_replacement_locked(
                    operation_id=pending.decision.operation_id,
                )
                self._revision += 1
                return None, self._exit_plan_stale_error(
                    pending.decision.operation_id,
                    reason="plan_identity_mismatch",
                )
            if not self._exit_owner_is_fresh_locked(
                pending,
            ):
                pending.claim_state = _PendingExitClaimState.CONSUMED
                self._revision += 1
                return None, self._exit_plan_stale_error(
                    pending.decision.operation_id,
                    reason="owner_observation_changed",
                )
            normalized, reason = _normalize_exit_plan(
                pending.decision,
                plan,
            )
            if normalized is None:
                pending.claim_state = _PendingExitClaimState.AVAILABLE
                return None, self._exit_plan_invalid_error(
                    pending.decision.operation_id,
                    reason=reason,
                )
            execution_continuation = WorkspaceLifecycleContinuation(
                continuation_id=self._identity_factory("continuation"),
                kind=WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
                operation_id=pending.decision.operation_id,
                decision_id=pending.decision.decision_id,
                workspace_id=self._workspace_id,
            )
            completion = _ExitPlanCompletion()
            claimed = _ClaimedExitPlan(
                pending.decision,
                pending.continuation,
                execution_continuation,
                normalized,
                completion,
            )
            journal = self._exit_journal
            if (
                journal is None
                or journal.operation_id != pending.decision.operation_id
            ):
                raise WorkspaceInvariantError("Exit progress journal is missing")
            journal.discard_tab_ids = {
                item.tab_id
                for item in normalized.tab_items
                if item.decision is ExitTabDecision.DISCARD
            }
            journal.planned_save_tab_ids = {
                item.tab_id
                for item in normalized.tab_items
                if item.decision is ExitTabDecision.SAVE
            }
            pending.claimed = claimed
            execution_pending = _PendingExit(
                pending.decision,
                execution_continuation,
                pending.frozen_tabs,
                claimed=claimed,
                return_only=True,
            )
            self._pending_exit[execution_continuation.continuation_id] = (
                execution_pending
            )
            pending.claim_state = _PendingExitClaimState.CONSUMED
            journal.result_status = WorkspaceLifecycleResultStatus.PENDING
            journal.pending_kind = WorkspaceLifecyclePendingKind.EXIT_EXECUTION
            journal.operation_phase = WorkspaceOperationPhase.PREPARING
            journal.decision = None
            journal.continuation = execution_continuation
            journal.continuation_claimed = False
            journal.completion = completion
            self._revision += 1
            return claimed, None

    def _exit_owner_is_fresh_locked(
        self,
        pending: _PendingExit,
    ) -> bool:
        try:
            observations, frozen = self._observe_exit_tabs_locked()
        except WorkspaceInvariantError:
            return False
        if observations != pending.decision.tabs:
            return False
        if len(self._tabs) != len(pending.frozen_tabs):
            return False
        for current, current_frozen, pending_frozen in zip(
            self._tabs,
            frozen,
            pending.frozen_tabs,
            strict=True,
        ):
            observation = pending_frozen.observation
            if (
                current_frozen.observation != observation
                or current is not pending_frozen.tab
                or current.session is not pending_frozen.session
                or current.tab_id != observation.tab_id
                or current.tab_revision != observation.expected_tab_revision
                or current.runtime_id != observation.runtime_id
                or current.runtime_revision
                != observation.expected_runtime_revision
                or current.runtime_generation
                != observation.expected_runtime_generation
            ):
                return False
        return True

    def _exit_plan_stale_error(
        self,
        operation_id: EntityId,
        *,
        reason: str,
    ) -> WorkspaceOperationError:
        return self._operation_error_value(
            WorkspaceOperationErrorCode.OPERATION_STALE,
            "Exit continuation or owner observation is stale",
            WorkspaceOperationPhase.WAITING_FOR_DECISION,
            operation_id=operation_id,
            details={"reason": reason},
        )

    def _exit_plan_invalid_error(
        self,
        operation_id: EntityId,
        *,
        reason: str,
    ) -> WorkspaceOperationError:
        return self._operation_error_value(
            WorkspaceOperationErrorCode.EXIT_PLAN_INVALID,
            "Exit plan does not cover the frozen aggregate decision",
            WorkspaceOperationPhase.WAITING_FOR_DECISION,
            operation_id=operation_id,
            details={"reason": reason},
        )

    def new_project(
        self, request: NewWorkspaceProjectRequest
    ) -> WorkspaceLifecycleResult:
        if not isinstance(request, NewWorkspaceProjectRequest):
            raise TypeError("request must be a NewWorkspaceProjectRequest")
        operation_id = self._identity_factory("new")
        try:
            with self._lock:
                self._admit_workspace(request.expected_workspace_revision)
                identity, reservation_id = self._reserve(
                    request.target, operation_id=operation_id
                )
            project = Project.create(
                name=request.project_name,
                sequence_name=request.sequence_name,
                timeline_name=request.timeline_name,
                program_settings=request.program_settings,
            )
            snapshot = create_project_semantic_snapshot(project)
            tab_id = self._identity_factory("tab")
            session_id = self._identity_factory("session")
            runtime_id = self._identity_factory("runtime")
            staged = _stage_project_session(
                _StageProjectSessionRequest(
                    operation_id=operation_id,
                    session_id=session_id,
                    project=project,
                    semantic_snapshot=snapshot,
                    source_kind=DocumentSourceKind.CANONICAL,
                    source_schema=PROJECT_JSON_SCHEMA,
                    path=identity.publication_path,
                    saved_baseline=snapshot,
                )
            )
            outcome = self._publish(
                operation_id=operation_id,
                project=project,
                snapshot=snapshot,
                target=identity.publication_path,
                replace_existing=request.replace_existing,
            )
            if outcome.disposition is not _ProjectPublicationDisposition.PUBLISHED:
                staged.discard(operation_id=operation_id)
                return self._publication_failure(
                    operation_id, reservation_id, outcome
                )
            return self._commit_new_or_open(
                operation_id=operation_id,
                reservation_id=reservation_id,
                staged=staged,
                tab_id=tab_id,
                runtime_id=runtime_id,
                identity=outcome.actual_target_identity,
            )
        except (WorkspaceOperationError, ProjectStorageError, ProjectFormatError) as error:
            with self._lock:
                self._release_operation_reservations(operation_id)
            return self._rejected(operation_id, error)

    def open_project(
        self, request: OpenWorkspaceProjectRequest
    ) -> WorkspaceLifecycleResult:
        if not isinstance(request, OpenWorkspaceProjectRequest):
            raise TypeError("request must be an OpenWorkspaceProjectRequest")
        return self._open(request.path, request.expected_workspace_revision)

    def open_recent(
        self, request: OpenRecentProjectRequest
    ) -> WorkspaceLifecycleResult:
        if not isinstance(request, OpenRecentProjectRequest):
            raise TypeError("request must be an OpenRecentProjectRequest")
        return self._open(request.path, request.expected_workspace_revision)

    def _open(self, path: Path, expected_revision: int) -> WorkspaceLifecycleResult:
        operation_id = self._identity_factory("open")
        try:
            with self._lock:
                self._admit_workspace(expected_revision)
                identity = self._inspect(path, _ProjectPathInspectionPurpose.PREPARE)
                if not identity.exists or not identity.is_regular_file:
                    raise self._operation_error_value(
                        WorkspaceOperationErrorCode.PATH_INVALID,
                        "Open target must be an existing regular file",
                        WorkspaceOperationPhase.LOADING,
                        operation_id=operation_id,
                        path=identity.publication_path,
                    )
                existing = self._find_identity_owner(identity)
                if existing is not None:
                    changed = self._current_tab_id != existing.tab_id
                    self._current_tab_id = existing.tab_id
                    if changed:
                        self._revision += 1
                    return self._result(
                        WorkspaceLifecycleResultStatus.NO_OP
                        if not changed
                        else WorkspaceLifecycleResultStatus.COMMITTED,
                        None if not changed else operation_id,
                    )
                identity, reservation_id = self._reserve_identity(
                    identity, operation_id=operation_id
                )
            source = _read_project_json_source(identity.publication_path)
            document = source.document
            schema = _schema(document)
            tab_id = self._identity_factory("tab")
            session_id = self._identity_factory("session")
            runtime_id = self._identity_factory("runtime")
            if schema == PROJECT_JSON_SCHEMA:
                project = Project.from_dict(document)
                snapshot = create_project_semantic_snapshot(project)
                staged = _stage_project_session(
                    _StageProjectSessionRequest(
                        operation_id=operation_id,
                        session_id=session_id,
                        project=project,
                        semantic_snapshot=snapshot,
                        source_kind=DocumentSourceKind.CANONICAL,
                        source_schema=schema,
                        path=identity.publication_path,
                        saved_baseline=snapshot,
                    )
                )
                fresh = self._inspect(
                    identity.publication_path,
                    _ProjectPathInspectionPurpose.PREPUBLICATION,
                )
                if not _same_observed_object(identity, fresh):
                    staged.discard(operation_id=operation_id)
                    raise self._operation_error_value(
                        WorkspaceOperationErrorCode.PATH_IDENTITY_CHANGED,
                        "Project changed while it was being opened",
                        WorkspaceOperationPhase.COMMITTING,
                        operation_id=operation_id,
                        path=identity.publication_path,
                    )
                return self._commit_new_or_open(
                    operation_id=operation_id,
                    reservation_id=reservation_id,
                    staged=staged,
                    tab_id=tab_id,
                    runtime_id=runtime_id,
                    identity=fresh,
                )
            if schema not in PROJECT_JSON_LEGACY_SCHEMAS:
                raise ProjectFormatError(
                    ProjectFormatErrorCode.UNSUPPORTED_SCHEMA,
                    "Unsupported Project JSON schema",
                    path="schema",
                    details={"schema": schema},
                )
            legacy = _legacy_project_from_dict(document)
            if len(legacy.timelines) > 1:
                raise ProjectMigrationError(
                    ProjectMigrationErrorCode.TIMELINE_COUNT_UNSUPPORTED,
                    "Multiple legacy Timelines cannot be represented by v0.3",
                    path="timelines",
                    details={"timeline_count": len(legacy.timelines)},
                )
            sequence_id = self._identity_factory("sequence")
            if legacy.timelines:
                source = legacy.timelines[0]
                timeline_id = source.id
                required_mode = ProjectMigrationMode.USE_EXISTING_GRAPH
                source_observation = LegacyTimelineObservation(
                    source.id, source.name, source.edit_rate
                )
            else:
                timeline_id = self._identity_factory("timeline")
                required_mode = ProjectMigrationMode.CREATE_EMPTY_GRAPH
                source_observation = None
            decision = LegacyMigrationDecision(
                decision_id=self._identity_factory("decision"),
                operation_id=operation_id,
                path=identity.publication_path,
                source_schema=schema,
                required_mode=required_mode,
                sequence_id=sequence_id,
                timeline_id=timeline_id,
                source_timeline=source_observation,
            )
            continuation = WorkspaceLifecycleContinuation(
                continuation_id=self._identity_factory("continuation"),
                kind=WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION,
                operation_id=operation_id,
                decision_id=decision.decision_id,
            )
            with self._lock:
                self._pending_legacy[continuation.continuation_id] = _PendingLegacyOpen(
                    operation_id,
                    reservation_id,
                    identity,
                    source.source_bytes,
                    document,
                    decision,
                    continuation,
                    tab_id,
                    session_id,
                    runtime_id,
                )
                self._revision += 1
            return WorkspaceLifecycleResult(
                status=WorkspaceLifecycleResultStatus.PENDING,
                operation_id=operation_id,
                workspace_state=self.observe(),
                pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
                decision=decision,
                continuation=continuation,
            )
        except (WorkspaceOperationError, ProjectStorageError, ProjectFormatError, ProjectMigrationError) as error:
            with self._lock:
                self._release_operation_reservations(operation_id)
            return self._rejected(operation_id, error)

    def continue_lifecycle(
        self, request: ContinueWorkspaceLifecycleRequest
    ) -> WorkspaceLifecycleResult:
        if not isinstance(request, ContinueWorkspaceLifecycleRequest):
            raise TypeError("request must be a ContinueWorkspaceLifecycleRequest")
        continuation = request.continuation
        if continuation.kind is WorkspaceLifecycleContinuationKind.LEGACY_MIGRATION:
            return self._continue_legacy(request)
        if continuation.kind is WorkspaceLifecycleContinuationKind.CLOSE_DIRTY:
            return self._continue_close(request)
        if continuation.kind is WorkspaceLifecycleContinuationKind.CLOSE_TASK:
            return self._continue_task_close(request)
        if continuation.kind is WorkspaceLifecycleContinuationKind.EXIT_APPLICATION:
            return self._continue_exit(request)
        return self._rejected(
            continuation.operation_id,
            self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_STALE,
                "Unsupported lifecycle continuation",
                WorkspaceOperationPhase.PREPARING,
                operation_id=continuation.operation_id,
            ),
        )

    def _continue_legacy(
        self, request: ContinueWorkspaceLifecycleRequest
    ) -> WorkspaceLifecycleResult:
        continuation = request.continuation
        pending, claim_error = self._claim_pending_legacy(continuation)
        if claim_error is not None:
            return self._rejected(continuation.operation_id, claim_error)
        if pending is None:
            raise WorkspaceInvariantError("Legacy continuation claim returned no pending")
        if request.cancel:
            self._consume_pending_legacy(continuation.continuation_id, pending)
            return self._result(
                WorkspaceLifecycleResultStatus.CANCELLED, pending.operation_id
            )
        intent = request.migration_intent
        if (
            intent is None
            or request.dirty_decision is not None
            or request.task_action is not None
            or intent.mode is not pending.decision.required_mode
            or intent.sequence_id != pending.decision.sequence_id
            or intent.timeline_id != pending.decision.timeline_id
        ):
            self._consume_pending_legacy(continuation.continuation_id, pending)
            return self._legacy_stale(
                pending.operation_id,
                subject="legacy migration decision",
                reason="decision_mismatch",
            )
        try:
            self._revalidate_legacy_source(pending)
        except WorkspaceOperationError as error:
            self._consume_pending_legacy(continuation.continuation_id, pending)
            return self._rejected(pending.operation_id, error)
        try:
            migration = migrate_legacy_project(pending.document, intent=intent)
            snapshot = create_project_semantic_snapshot(migration.project)
            staged = _stage_project_session(
                _StageProjectSessionRequest(
                    operation_id=pending.operation_id,
                    session_id=pending.session_id,
                    project=migration.project,
                    semantic_snapshot=snapshot,
                    source_kind=DocumentSourceKind.LEGACY,
                    source_schema=migration.source_schema,
                    path=pending.identity.publication_path,
                    saved_baseline=snapshot,
                )
            )
        except (ProjectMigrationError, ProjectFormatError) as error:
            self._restore_pending_legacy(continuation.continuation_id, pending)
            return self._rejected(pending.operation_id, error)

        try:
            fresh = self._revalidate_legacy_source(pending)
        except WorkspaceOperationError as error:
            staged.discard(operation_id=pending.operation_id)
            self._consume_pending_legacy(continuation.continuation_id, pending)
            return self._rejected(pending.operation_id, error)

        return self._commit_pending_legacy(
            continuation_id=continuation.continuation_id,
            pending=pending,
            staged=staged,
            identity=fresh,
        )

    def _claim_pending_legacy(
        self, continuation: WorkspaceLifecycleContinuation
    ) -> tuple[_PendingLegacyOpen | None, WorkspaceOperationError | None]:
        with self._lock:
            pending = self._pending_legacy.get(continuation.continuation_id)
            if pending is None:
                reason = "unknown"
            elif pending.continuation != continuation:
                reason = "mismatch"
            elif pending.claim_state is _PendingLegacyOpenClaimState.IN_FLIGHT:
                reason = "in_flight"
            else:
                pending.claim_state = _PendingLegacyOpenClaimState.IN_FLIGHT
                return pending, None
        return None, self._legacy_stale_error(
            continuation.operation_id,
            subject="legacy continuation",
            reason=reason,
        )

    def _restore_pending_legacy(
        self, continuation_id: EntityId, pending: _PendingLegacyOpen
    ) -> None:
        with self._lock:
            current = self._pending_legacy.get(continuation_id)
            if (
                current is pending
                and current.claim_state is _PendingLegacyOpenClaimState.IN_FLIGHT
            ):
                current.claim_state = _PendingLegacyOpenClaimState.AVAILABLE

    def _commit_pending_legacy(
        self,
        *,
        continuation_id: EntityId,
        pending: _PendingLegacyOpen,
        staged: _StagedProjectSession,
        identity: _ProjectPathIdentity,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            current = self._pending_legacy.get(continuation_id)
            if (
                current is not pending
                or current.claim_state is not _PendingLegacyOpenClaimState.IN_FLIGHT
            ):
                raise WorkspaceInvariantError("Legacy continuation claim was lost")
            if pending.reservation_id != pending.operation_id:
                raise WorkspaceInvariantError(
                    "Legacy continuation reservation correlation is invalid"
                )
            reservation = self._reservations.get(pending.reservation_id)
            if reservation is not pending.identity:
                raise WorkspaceInvariantError(
                    "Legacy continuation reservation was lost"
                )
            try:
                published = staged._consume_for_workspace_commit(
                    operation_id=pending.operation_id
                )
            except (RuntimeError, TypeError, ValueError) as error:
                raise WorkspaceInvariantError(
                    "Legacy staged ProjectSession correlation is invalid"
                ) from error
            del self._pending_legacy[continuation_id]
            tab = _Tab(
                pending.tab_id,
                published.session,
                pending.runtime_id,
                0,
                0,
                0,
                identity,
            )
            self._tabs.append(tab)
            self._current_tab_id = tab.tab_id
            del self._reservations[pending.reservation_id]
            self._revision += 1
        return self._result(
            WorkspaceLifecycleResultStatus.COMMITTED,
            pending.operation_id,
        )

    def _revalidate_legacy_source(
        self, pending: _PendingLegacyOpen
    ) -> _ProjectPathIdentity:
        try:
            before = self._inspect(
                pending.identity.publication_path,
                _ProjectPathInspectionPurpose.PREPUBLICATION,
            )
        except WorkspaceOperationError as error:
            raise self._legacy_source_stale_error(
                pending,
                reason="source_identity_unavailable_before_read",
                cause_code=error.code.value,
            ) from error
        if not _same_observed_object(pending.identity, before):
            raise self._legacy_source_identity_changed(pending, "before_read")

        try:
            fresh_bytes = pending.identity.publication_path.read_bytes()
        except OSError as error:
            raise self._legacy_source_stale_error(
                pending,
                reason="source_bytes_unavailable",
                cause_code=type(error).__name__,
            ) from error

        try:
            after = self._inspect(
                pending.identity.publication_path,
                _ProjectPathInspectionPurpose.PREPUBLICATION,
            )
        except WorkspaceOperationError as error:
            raise self._legacy_source_stale_error(
                pending,
                reason="source_identity_unavailable_after_read",
                cause_code=error.code.value,
            ) from error
        if (
            not _same_observed_object(before, after)
            or not _same_observed_object(pending.identity, after)
        ):
            raise self._legacy_source_identity_changed(pending, "after_read")
        if fresh_bytes != pending.source_bytes:
            raise self._legacy_source_stale_error(
                pending,
                reason="source_bytes_changed",
            )
        return after

    def _legacy_source_identity_changed(
        self, pending: _PendingLegacyOpen, observation: str
    ) -> WorkspaceOperationError:
        return self._operation_error_value(
            WorkspaceOperationErrorCode.PATH_IDENTITY_CHANGED,
            "Legacy source identity changed before migration commit",
            WorkspaceOperationPhase.COMMITTING,
            operation_id=pending.operation_id,
            path=pending.identity.publication_path,
            details={
                "reason": "source_identity_changed",
                "observation": observation,
            },
        )

    def _legacy_source_stale_error(
        self,
        pending: _PendingLegacyOpen,
        *,
        reason: str,
        cause_code: str | None = None,
    ) -> WorkspaceOperationError:
        return self._operation_error_value(
            WorkspaceOperationErrorCode.OPERATION_STALE,
            "Legacy source bytes could not be proven unchanged",
            WorkspaceOperationPhase.COMMITTING,
            operation_id=pending.operation_id,
            path=pending.identity.publication_path,
            cause_code=cause_code,
            details={"reason": reason},
        )

    def _consume_pending_legacy(
        self, continuation_id: EntityId, pending: _PendingLegacyOpen
    ) -> None:
        with self._lock:
            current = self._pending_legacy.get(continuation_id)
            if (
                current is not pending
                or current.claim_state is not _PendingLegacyOpenClaimState.IN_FLIGHT
            ):
                raise WorkspaceInvariantError("Legacy continuation claim was lost")
            del self._pending_legacy[continuation_id]
            self._reservations.pop(pending.reservation_id, None)
            self._revision += 1

    def save_project(
        self, request: SaveWorkspaceProjectRequest
    ) -> WorkspaceLifecycleResult:
        if not isinstance(request, SaveWorkspaceProjectRequest):
            raise TypeError("request must be a SaveWorkspaceProjectRequest")
        operation_id = self._identity_factory("save")
        try:
            with self._lock:
                self._admit_persistent_mutation_locked(operation_id=operation_id)
                tab, observation = self._exact_save_tab_locked(request)
                self._revalidate_claim(tab)
                self._admit_lifecycle_idle_locked(
                    tab=tab,
                    operation_id=operation_id,
                )
            candidate = tab.session._freeze_save_candidate(
                operation_id=operation_id
            )
            if isinstance(candidate, ProjectSessionOperationResult):
                status = (
                    WorkspaceLifecycleResultStatus.NO_OP
                    if candidate.status is ProjectSessionOperationStatus.NO_OP
                    else WorkspaceLifecycleResultStatus.REJECTED
                )
                return self._result(
                    status,
                    candidate.operation_id,
                    project_session_result=candidate,
                    error=candidate.error,
                )
            with self._lock:
                self._admit_persistent_mutation_locked(operation_id=operation_id)
                if tab not in self._tabs:
                    raise self._operation_error_value(
                        WorkspaceOperationErrorCode.OPERATION_STALE,
                        "Save tab disappeared during preparation",
                        WorkspaceOperationPhase.PREPARING,
                        operation_id=operation_id,
                        tab_id=tab.tab_id,
                    )
                self._admit_lifecycle_idle_locked(
                    tab=tab,
                    operation_id=operation_id,
                )
                admission = tab.session._admit_frozen_save(candidate)
                if isinstance(admission, _PreparedSave):
                    self._register_lifecycle_operation_locked(
                        operation_id=operation_id,
                        operation_kind=WorkspaceOperationKind.SAVE_PROJECT,
                        tab=tab,
                    )
                    tab.tab_revision += 1
                    self._revision += 1
            prepared = tab.session._resolve_save_admission(admission)
            if isinstance(prepared, ProjectSessionOperationResult):
                return self._result(
                    WorkspaceLifecycleResultStatus.REJECTED,
                    prepared.operation_id,
                    project_session_result=prepared,
                    error=prepared.error,
                )
            return self._publish_session_save(tab, prepared, replace_existing=True)
        except WorkspaceOperationError as error:
            return self._rejected(operation_id, error)

    def save_project_as(
        self, request: SaveWorkspaceProjectAsRequest
    ) -> WorkspaceLifecycleResult:
        if not isinstance(request, SaveWorkspaceProjectAsRequest):
            raise TypeError("request must be a SaveWorkspaceProjectAsRequest")
        operation_id: EntityId | None = None
        try:
            with self._lock:
                self._admit_persistent_mutation_locked(operation_id=None)
                tab, observation = self._exact_save_tab_locked(request)
                self._admit_lifecycle_idle_locked(
                    tab=tab,
                    operation_id=None,
                )
                target = self._inspect(request.target, _ProjectPathInspectionPurpose.PREPARE)
                if target.location_key == tab.identity.location_key or (
                    target.object_key is not None
                    and target.object_key == tab.identity.object_key
                ):
                    save = SaveWorkspaceProjectRequest(
                        tab_id=request.tab_id,
                        session_id=request.session_id,
                        expected_tab_revision=request.expected_tab_revision,
                        expected_session_revision=request.expected_session_revision,
                        expected_project_revision=request.expected_project_revision,
                    )
                else:
                    save = None
            if save is not None:
                return self.save_project(save)
            operation_id = self._identity_factory("save-as")
            with self._lock:
                self._admit_persistent_mutation_locked(operation_id=operation_id)
                tab, observation = self._exact_save_tab_locked(request)
                self._admit_lifecycle_idle_locked(
                    tab=tab,
                    operation_id=operation_id,
                )
                target, reservation_id = self._reserve_identity(
                    target, operation_id=operation_id
                )
            candidate = tab.session._freeze_save_candidate(
                operation_id=operation_id,
                target=target.publication_path,
            )
            if isinstance(candidate, ProjectSessionOperationResult):
                with self._lock:
                    self._reservations.pop(reservation_id, None)
                return self._result(
                    WorkspaceLifecycleResultStatus.REJECTED,
                    candidate.operation_id,
                    project_session_result=candidate,
                    error=candidate.error,
                )
            with self._lock:
                self._admit_persistent_mutation_locked(operation_id=operation_id)
                if tab not in self._tabs:
                    self._reservations.pop(reservation_id, None)
                    raise self._operation_error_value(
                        WorkspaceOperationErrorCode.OPERATION_STALE,
                        "Save As tab disappeared during preparation",
                        WorkspaceOperationPhase.PREPARING,
                        operation_id=operation_id,
                        tab_id=tab.tab_id,
                    )
                self._admit_lifecycle_idle_locked(
                    tab=tab,
                    operation_id=operation_id,
                )
                admission = tab.session._admit_frozen_save(candidate)
                if isinstance(admission, _PreparedSave):
                    self._register_lifecycle_operation_locked(
                        operation_id=operation_id,
                        operation_kind=WorkspaceOperationKind.SAVE_PROJECT_AS,
                        tab=tab,
                    )
                    tab.tab_revision += 1
                    self._revision += 1
            prepared = tab.session._resolve_save_admission(admission)
            if isinstance(prepared, ProjectSessionOperationResult):
                with self._lock:
                    self._reservations.pop(reservation_id, None)
                return self._result(
                    WorkspaceLifecycleResultStatus.REJECTED,
                    prepared.operation_id,
                    project_session_result=prepared,
                    error=prepared.error,
                )
            try:
                outcome = self._publish(
                    operation_id=operation_id,
                    project=prepared.project,
                    snapshot=prepared.semantic_snapshot,
                    target=target.publication_path,
                    replace_existing=request.replace_existing,
                )
            except ProjectStorageError as error:
                return self._reject_session_save(
                    tab=tab,
                    prepared=prepared,
                    error=error,
                    reservation_id=reservation_id,
                )
            if outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
                return self._reject_session_save(
                    tab=tab,
                    prepared=prepared,
                    error=outcome.error,
                    reservation_id=reservation_id,
                )
            if outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN:
                self._quarantine(operation_id, outcome)
            actual = outcome.actual_target_identity
            if actual is None:
                self._quarantine(operation_id, outcome)
            with self._lock:
                completion = tab.session._commit_save_as_state(prepared)
                tab.identity = actual
                tab.tab_revision += 1
                self._reservations.pop(reservation_id, None)
                self._clear_lifecycle_operation_locked(
                    operation_id=operation_id,
                    tab_id=tab.tab_id,
                )
                exit_operation_id = self._advance_waiting_exit_dependency_locked(
                    tab_id=tab.tab_id,
                    owner_operation_id=operation_id,
                )
                self._revision += 1
                workspace_state = self._observe_locked()
            result = tab.session._resolve_save_completion(completion)
            if exit_operation_id is not None:
                self._complete_exit(exit_operation_id)
            return self._result_from_state(
                WorkspaceLifecycleResultStatus.COMMITTED,
                operation_id,
                workspace_state,
                project_session_result=result,
            )
        except WorkspaceOperationError as error:
            with self._lock:
                if operation_id is not None:
                    self._release_operation_reservations(operation_id)
            return self._rejected(operation_id, error)

    def _publish_session_save(
        self, tab: _Tab, prepared: _PreparedSave, *, replace_existing: bool
    ) -> WorkspaceLifecycleResult:
        try:
            outcome = self._publish(
                operation_id=prepared.operation_id,
                project=prepared.project,
                snapshot=prepared.semantic_snapshot,
                target=prepared.path,
                replace_existing=replace_existing,
            )
        except ProjectStorageError as error:
            return self._reject_session_save(
                tab=tab,
                prepared=prepared,
                error=error,
            )
        if outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
            return self._reject_session_save(
                tab=tab,
                prepared=prepared,
                error=outcome.error,
            )
        if outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN:
            self._quarantine(prepared.operation_id, outcome)
        actual = outcome.actual_target_identity
        if actual is None:
            self._quarantine(prepared.operation_id, outcome)
        with self._lock:
            completion = tab.session._complete_save_state(
                prepared,
                succeeded=True,
            )
            if not isinstance(completion, _CompletedSaveState):
                raise WorkspaceInvariantError(
                    "Published Save lost its exact ProjectSession owner"
                )
            tab.identity = actual
            self._clear_lifecycle_operation_locked(
                operation_id=prepared.operation_id,
                tab_id=tab.tab_id,
            )
            tab.tab_revision += 1
            exit_operation_id = self._advance_waiting_exit_dependency_locked(
                tab_id=tab.tab_id,
                owner_operation_id=prepared.operation_id,
            )
            self._revision += 1
            workspace_state = self._observe_locked()
        result = tab.session._resolve_save_completion(completion)
        if exit_operation_id is not None:
            self._complete_exit(exit_operation_id)
        return self._result_from_state(
            WorkspaceLifecycleResultStatus.COMMITTED,
            prepared.operation_id,
            workspace_state,
            project_session_result=result,
        )

    def _reject_session_save(
        self,
        *,
        tab: _Tab,
        prepared: _PreparedSave,
        error: ProjectSessionError | ProjectStorageError | None,
        reservation_id: EntityId | None = None,
    ) -> WorkspaceLifecycleResult:
        if not isinstance(error, (ProjectSessionError, ProjectStorageError)):
            raise WorkspaceInvariantError(
                "NOT_PUBLISHED Save outcome is missing its typed error"
            )
        with self._lock:
            completion = tab.session._complete_save_state(
                prepared,
                error=error,
            )
            if not isinstance(completion, _CompletedSaveState):
                raise WorkspaceInvariantError(
                    "Save failure lost its exact ProjectSession owner"
                )
            if reservation_id is not None:
                self._reservations.pop(reservation_id, None)
            self._clear_lifecycle_operation_locked(
                operation_id=prepared.operation_id,
                tab_id=tab.tab_id,
            )
            tab.tab_revision += 1
            exit_operation_id = self._advance_waiting_exit_dependency_locked(
                tab_id=tab.tab_id,
                owner_operation_id=prepared.operation_id,
            )
            self._revision += 1
            workspace_state = self._observe_locked()
        result = tab.session._resolve_save_completion(completion)
        if exit_operation_id is not None:
            self._complete_exit(exit_operation_id)
        return self._result_from_state(
            WorkspaceLifecycleResultStatus.REJECTED,
            prepared.operation_id,
            workspace_state,
            project_session_result=result,
            error=error,
        )

    def switch_current_tab(
        self, request: SwitchCurrentTabRequest
    ) -> WorkspaceLifecycleResult:
        try:
            with self._lock:
                self._admit_current_switch_locked(request.expected_workspace_revision)
                self._tab(request.tab_id)
                if self._current_tab_id == request.tab_id:
                    return self._result(WorkspaceLifecycleResultStatus.NO_OP, None)
                self._current_tab_id = request.tab_id
                self._revision += 1
            return self._result(
                WorkspaceLifecycleResultStatus.COMMITTED,
                self._identity_factory("switch"),
            )
        except WorkspaceOperationError as error:
            return self._rejected(None, error)

    def reorder_tabs(
        self, request: ReorderProjectTabsRequest
    ) -> WorkspaceLifecycleResult:
        try:
            with self._lock:
                self._admit_workspace(request.expected_workspace_revision)
                if set(request.tab_ids) != {tab.tab_id for tab in self._tabs} or len(
                    request.tab_ids
                ) != len(self._tabs):
                    raise self._operation_error_value(
                        WorkspaceOperationErrorCode.OPERATION_STALE,
                        "Reorder must name each exact tab once",
                        WorkspaceOperationPhase.COMMITTING,
                    )
                if tuple(tab.tab_id for tab in self._tabs) == request.tab_ids:
                    return self._result(WorkspaceLifecycleResultStatus.NO_OP, None)
                by_id = {tab.tab_id: tab for tab in self._tabs}
                self._tabs = [by_id[tab_id] for tab_id in request.tab_ids]
                self._revision += 1
            return self._result(
                WorkspaceLifecycleResultStatus.COMMITTED,
                self._identity_factory("reorder"),
            )
        except WorkspaceOperationError as error:
            return self._rejected(None, error)

    def close_tab(
        self, request: CloseProjectTabRequest
    ) -> WorkspaceLifecycleResult:
        if not isinstance(request, CloseProjectTabRequest):
            raise TypeError("request must be a CloseProjectTabRequest")
        operation_id = self._identity_factory("close")
        rejected_preparation = None
        rejected_workspace_state = None
        try:
            with self._lock:
                self._admit_workspace(request.expected_workspace_revision)
                tab, observation = self._exact_tab(request)
                if tab.runtime_id != request.expected_runtime_id:
                    raise self._operation_error_value(
                        WorkspaceOperationErrorCode.OPERATION_STALE,
                        "Close runtime identity is stale",
                        WorkspaceOperationPhase.PREPARING,
                        operation_id=operation_id,
                        tab_id=tab.tab_id,
                    )
                if (
                    tab.runtime_revision != request.expected_runtime_revision
                    or tab.runtime_generation != request.expected_runtime_generation
                ):
                    raise self._operation_error_value(
                        WorkspaceOperationErrorCode.OPERATION_STALE,
                        "Close runtime observation is stale",
                        WorkspaceOperationPhase.PREPARING,
                        operation_id=operation_id,
                        tab_id=tab.tab_id,
                    )
                self._admit_lifecycle_idle_locked(
                    tab=tab,
                    operation_id=operation_id,
                )
                self._register_lifecycle_operation_locked(
                    operation_id=operation_id,
                    operation_kind=WorkspaceOperationKind.CLOSE_TAB,
                    tab=tab,
                )
                preparation = tab.session._prepare_close_state(
                    operation_id=operation_id
                )
                if not isinstance(preparation, _PreparedClose):
                    self._clear_lifecycle_operation_locked(
                        operation_id=operation_id,
                        tab_id=tab.tab_id,
                    )
                    rejected_preparation = preparation
                    rejected_workspace_state = self._observe_locked()
                elif observation.is_dirty:
                    prepared = preparation
                    exit_observation = tab.session._observe_exit()
                    if (
                        exit_observation.status
                        is not ProjectSessionStatus.CLOSE_PREPARING
                        or exit_observation.operation_id != operation_id
                        or prepared.operation_id != operation_id
                        or prepared.session_id != tab.session.session_id
                    ):
                        raise WorkspaceInvariantError(
                            "Prepared dirty Close observation is inconsistent"
                        )
                    tab.tab_revision += 1
                    self._revision += 1
                    decision = CloseDirtyDecision(
                        decision_id=self._identity_factory("decision"),
                        operation_id=operation_id,
                        tab_id=tab.tab_id,
                        session_id=tab.session.session_id,
                        expected_tab_revision=tab.tab_revision,
                        expected_session_revision=exit_observation.session_revision,
                        runtime_id=tab.runtime_id,
                        expected_runtime_revision=tab.runtime_revision,
                        expected_runtime_generation=tab.runtime_generation,
                        semantic_sha256=exit_observation.semantic_sha256,
                        path=exit_observation.path,
                        allowed=(ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
                    )
                    continuation = WorkspaceLifecycleContinuation(
                        continuation_id=self._identity_factory("continuation"),
                        kind=WorkspaceLifecycleContinuationKind.CLOSE_DIRTY,
                        operation_id=operation_id,
                        decision_id=decision.decision_id,
                        tab_id=tab.tab_id,
                        session_id=tab.session.session_id,
                        expected_tab_revision=tab.tab_revision,
                        expected_session_revision=exit_observation.session_revision,
                        runtime_id=tab.runtime_id,
                        expected_runtime_revision=tab.runtime_revision,
                        expected_runtime_generation=tab.runtime_generation,
                    )
                    self._pending_close[continuation.continuation_id] = _PendingClose(
                        request, decision, continuation, prepared
                    )
                    return WorkspaceLifecycleResult(
                        WorkspaceLifecycleResultStatus.PENDING,
                        operation_id,
                        self._observe_locked(),
                        pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
                        decision=decision,
                        continuation=continuation,
                    )
                else:
                    prepared = preparation
                    task_result = self._install_close_task_decision_locked(
                        tab=tab,
                        operation_id=operation_id,
                        prepared=prepared,
                    )
            if rejected_preparation is not None:
                rejected = tab.session._resolve_close_preparation(
                    rejected_preparation
                )
                return self._result_from_state(
                    WorkspaceLifecycleResultStatus.REJECTED,
                    operation_id,
                    rejected_workspace_state,
                    project_session_result=rejected,
                    error=rejected.error,
                )
            if task_result is not None:
                return task_result
            return self._commit_clean_close(tab, operation_id, prepared)
        except WorkspaceOperationError as error:
            return self._rejected(operation_id, error)

    def _install_close_task_decision_locked(
        self,
        *,
        tab: _Tab,
        operation_id: EntityId,
        prepared: _PreparedClose,
    ) -> WorkspaceLifecycleResult | None:
        task = self._active_task_locked(tab)
        if task is None:
            return None
        port = tab.active_task
        if port is None:
            raise WorkspaceInvariantError("Active task lost its owner port")
        session = self._tab_exit_observation_locked(tab)
        if (
            session.status is not ProjectSessionStatus.CLOSE_PREPARING
            or session.operation_id != operation_id
            or prepared.operation_id != operation_id
            or prepared.session_id != session.session_id
        ):
            raise WorkspaceInvariantError(
                "Close task decision lost its ProjectSession preparation"
            )
        allowed = [CloseTaskAction.WAIT]
        if ExitTaskAction.CANCEL in task.allowed:
            allowed.append(CloseTaskAction.CANCEL)
        allowed.append(CloseTaskAction.RETURN_TO_EDITING)
        tab.tab_revision += 1
        self._revision += 1
        decision = CloseTaskDecision(
            decision_id=self._identity_factory("decision"),
            operation_id=operation_id,
            tab_id=tab.tab_id,
            session_id=session.session_id,
            expected_tab_revision=tab.tab_revision,
            expected_session_revision=session.session_revision,
            runtime_id=tab.runtime_id,
            expected_runtime_revision=tab.runtime_revision,
            expected_runtime_generation=tab.runtime_generation,
            task_observation_id=task.task_observation_id,
            allowed=tuple(allowed),
        )
        continuation = WorkspaceLifecycleContinuation(
            continuation_id=self._identity_factory("continuation"),
            kind=WorkspaceLifecycleContinuationKind.CLOSE_TASK,
            operation_id=operation_id,
            decision_id=decision.decision_id,
            tab_id=tab.tab_id,
            session_id=session.session_id,
            expected_tab_revision=tab.tab_revision,
            expected_session_revision=session.session_revision,
            runtime_id=tab.runtime_id,
            expected_runtime_revision=tab.runtime_revision,
            expected_runtime_generation=tab.runtime_generation,
        )
        pending = _PendingTaskClose(
            decision,
            continuation,
            prepared,
            port,
            task,
        )
        self._pending_task_close[continuation.continuation_id] = pending
        return WorkspaceLifecycleResult(
            WorkspaceLifecycleResultStatus.PENDING,
            operation_id,
            self._observe_locked(),
            pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
            decision=decision,
            continuation=continuation,
        )

    def _continue_close(
        self, request: ContinueWorkspaceLifecycleRequest
    ) -> WorkspaceLifecycleResult:
        continuation = request.continuation
        pending, claim_error = self._claim_pending_close(continuation)
        if claim_error is not None:
            return self._rejected(continuation.operation_id, claim_error)
        if pending is None:
            raise WorkspaceInvariantError("Close continuation claim returned no pending")
        if request.cancel:
            return self._cancel_pending_close(
                continuation_id=continuation.continuation_id,
                pending=pending,
            )
        if request.dirty_decision not in pending.decision.allowed:
            self._restore_pending_close(continuation.continuation_id, pending)
            return self._rejected(
                continuation.operation_id,
                self._close_stale_error(
                    continuation.operation_id,
                    reason="decision_mismatch",
                ),
            )
        if request.dirty_decision is ExitTabDecision.DISCARD:
            return self._discard_pending_close(
                continuation_id=continuation.continuation_id,
                pending=pending,
            )
        prepared_publication = self._prepare_pending_close_save(
            continuation_id=continuation.continuation_id,
            pending=pending,
        )
        if isinstance(prepared_publication, WorkspaceLifecycleResult):
            return prepared_publication
        return self._publish_pending_close_save(
            continuation_id=continuation.continuation_id,
            pending=pending,
            publication=prepared_publication,
        )

    def _continue_task_close(
        self,
        request: ContinueWorkspaceLifecycleRequest,
    ) -> WorkspaceLifecycleResult:
        continuation = request.continuation
        with self._lock:
            pending = self._pending_task_close.get(continuation.continuation_id)
            if pending is None:
                reason = "unknown"
            elif pending.continuation != continuation:
                reason = "mismatch"
            elif pending.claim_state is _PendingCloseClaimState.IN_FLIGHT:
                reason = "in_flight"
            elif pending.accepted is not None:
                reason = "consumed"
            else:
                pending.claim_state = _PendingCloseClaimState.IN_FLIGHT
                reason = None
        if reason is not None:
            return self._rejected(
                continuation.operation_id,
                self._close_stale_error(
                    continuation.operation_id,
                    reason=reason,
                ),
            )
        if pending is None:
            raise WorkspaceInvariantError("Close task claim lost its pending owner")
        action = request.task_action
        if request.cancel:
            action = CloseTaskAction.RETURN_TO_EDITING
        if action not in pending.decision.allowed:
            with self._lock:
                pending.claim_state = _PendingCloseClaimState.AVAILABLE
            return self._rejected(
                continuation.operation_id,
                self._close_stale_error(
                    continuation.operation_id,
                    reason="decision_mismatch",
                ),
            )
        with self._lock:
            tab = next(
                (item for item in self._tabs if item.tab_id == pending.decision.tab_id),
                None,
            )
            session = None if tab is None else self._tab_exit_observation_locked(tab)
            task = None if tab is None else self._active_task_locked(tab)
            exact = (
                tab is not None
                and tab.active_task is pending.port
                and tab.session.session_id == pending.decision.session_id
                and tab.tab_revision == pending.decision.expected_tab_revision
                and tab.runtime_id == pending.decision.runtime_id
                and tab.runtime_revision == pending.decision.expected_runtime_revision
                and tab.runtime_generation
                == pending.decision.expected_runtime_generation
                and session is not None
                and session.status is ProjectSessionStatus.CLOSE_PREPARING
                and session.operation_id == pending.decision.operation_id
                and session.session_revision
                == pending.decision.expected_session_revision
                and task is not None
                and task == pending.task
            )
            if not exact:
                pending.claim_state = _PendingCloseClaimState.AVAILABLE
                stale = True
            else:
                stale = False
                if action is CloseTaskAction.RETURN_TO_EDITING:
                    completion = tab.session._cancel_close_state(pending.prepared)
                    state = (
                        completion.state
                        if isinstance(completion, _CompletedCloseState)
                        else None
                    )
                    if (
                        not isinstance(completion, _CompletedCloseState)
                        or completion.status
                        is not ProjectSessionOperationStatus.CANCELLED
                        or state is None
                        or state.status is not ProjectSessionStatus.READY
                    ):
                        raise WorkspaceInvariantError(
                            "Close task Return produced an invalid session state"
                        )
                    del self._pending_task_close[continuation.continuation_id]
                    self._clear_lifecycle_operation_locked(
                        operation_id=pending.decision.operation_id,
                        tab_id=tab.tab_id,
                    )
                    tab.tab_revision += 1
                    self._revision += 1
                    workspace_state = self._observe_locked()
                else:
                    tab.runtime_generation += 1
                    tab.runtime_revision += 1
                    accepted = tab.session._begin_close_state(pending.prepared)
                    accepted_state = (
                        accepted.state
                        if isinstance(accepted, _CompletedCloseState)
                        else None
                    )
                    if (
                        not isinstance(accepted, _CompletedCloseState)
                        or accepted.status
                        is not ProjectSessionOperationStatus.COMMITTED
                        or accepted_state is None
                        or accepted_state.status is not ProjectSessionStatus.CLOSING
                    ):
                        raise WorkspaceInvariantError(
                            "Close task acceptance produced an invalid session state"
                        )
                    tab.tab_revision += 1
                    clean = _CleanCloseAcceptance(
                        pending.decision.operation_id,
                        tab.tab_id,
                        tab.session.session_id,
                        tab.runtime_id,
                        tab.runtime_revision,
                        tab.runtime_generation,
                        accepted_state.path,
                        accepted_state.semantic_snapshot.sha256,
                    )
                    pending.accepted = accepted
                    pending.clean = clean
                    pending.accepted_tab_revision = tab.tab_revision
                    self._revision += 1
                    workspace_state = self._observe_locked()
        if stale:
            return self._rejected(
                continuation.operation_id,
                self._close_stale_error(
                    continuation.operation_id,
                    reason="owner_mismatch",
                ),
            )
        if action is CloseTaskAction.RETURN_TO_EDITING:
            inner = tab.session._resolve_close_completion(completion)
            return self._result_from_state(
                WorkspaceLifecycleResultStatus.CANCELLED,
                pending.decision.operation_id,
                workspace_state,
                project_session_result=inner,
            )
        tab.session._resolve_close_completion(accepted)
        if action is CloseTaskAction.CANCEL:
            pending.port.request_exit_task_action(
                pending.task.task_observation_id,
                ExitTaskAction.CANCEL,
            )
        return WorkspaceLifecycleResult(
            WorkspaceLifecycleResultStatus.PENDING,
            pending.decision.operation_id,
            workspace_state,
            pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
        )

    def _prepare_pending_close_save(
        self,
        *,
        continuation_id: EntityId,
        pending: _PendingClose,
    ) -> _PreparedClosePublication | WorkspaceLifecycleResult:
        if pending.publication is not None:
            return pending.publication
        with self._lock:
            current = self._pending_close.get(continuation_id)
            tab = next(
                (tab for tab in self._tabs if tab.tab_id == pending.decision.tab_id),
                None,
            )
            if (
                current is not pending
                or current.claim_state is not _PendingCloseClaimState.IN_FLIGHT
            ):
                tab = None
        if tab is None:
            self._restore_pending_close(continuation_id, pending)
            return self._rejected(
                pending.decision.operation_id,
                self._close_stale_error(
                    pending.decision.operation_id,
                    reason="owner_mismatch",
                ),
            )
        candidate = tab.session._freeze_close_save_candidate(pending.prepared)
        if isinstance(candidate, _CloseStateRejection):
            with self._lock:
                current = self._pending_close.get(continuation_id)
                if (
                    current is pending
                    and current.claim_state is _PendingCloseClaimState.IN_FLIGHT
                ):
                    current.claim_state = _PendingCloseClaimState.AVAILABLE
                workspace_state = self._observe_locked()
            rejected = tab.session._resolve_close_save_admission(candidate)
            return self._result_from_state(
                WorkspaceLifecycleResultStatus.REJECTED,
                pending.decision.operation_id,
                workspace_state,
                project_session_result=rejected,
                error=rejected.error,
            )
        if not isinstance(candidate, _FrozenCloseSaveCandidate):
            raise WorkspaceInvariantError("Close Save freeze returned invalid evidence")
        rejected_admission = None
        rejected_workspace_state = None
        with self._lock:
            current = self._pending_close.get(continuation_id)
            tab = next(
                (tab for tab in self._tabs if tab.tab_id == pending.decision.tab_id),
                None,
            )
            if (
                current is not pending
                or current.claim_state is not _PendingCloseClaimState.IN_FLIGHT
                or tab is None
                or tab.session.session_id != pending.decision.session_id
            ):
                admission = None
            else:
                admission = tab.session._admit_frozen_close_save_state(candidate)
            if isinstance(admission, _PreparedCloseSave):
                prepared_save = admission
                tab.tab_revision += 1
                self._revision += 1
            elif isinstance(admission, _CloseStateRejection):
                current.claim_state = _PendingCloseClaimState.AVAILABLE
                rejected_admission = admission
                rejected_workspace_state = self._observe_locked()
            else:
                raise WorkspaceInvariantError(
                    "Prepared Close Save owner changed before admission"
                )
        if rejected_admission is not None:
            rejected = tab.session._resolve_close_save_admission(rejected_admission)
            return self._result_from_state(
                WorkspaceLifecycleResultStatus.REJECTED,
                pending.decision.operation_id,
                rejected_workspace_state,
                project_session_result=rejected,
                error=rejected.error,
            )
        try:
            plan = self._storage.prepare_publication(
                _PrepareProjectPublicationRequest(
                    operation_id=prepared_save.operation_id,
                    project=prepared_save.project,
                    semantic_snapshot=prepared_save.semantic_snapshot,
                    target=prepared_save.path,
                    replace_existing=True,
                )
            )
        except ProjectStorageError as error:
            with self._lock:
                failure = self._reject_prepublication_close_save_locked(
                    continuation_id=continuation_id,
                    pending=pending,
                    tab=tab,
                    prepared=prepared_save,
                    error=error,
                    expected_publication=None,
                )
            return self._resolve_close_failure(failure)
        publication = _PreparedClosePublication(prepared_save, plan)
        with self._lock:
            current = self._pending_close.get(continuation_id)
            observation = self._tab_exit_observation_locked(tab)
            if (
                current is not pending
                or current.claim_state is not _PendingCloseClaimState.IN_FLIGHT
                or current.publication is not None
                or tab not in self._tabs
                or tab.session.session_id != pending.decision.session_id
                or observation.status is not ProjectSessionStatus.SAVING
                or observation.operation_id != pending.decision.operation_id
                or observation.session_revision
                != pending.decision.expected_session_revision + 1
                or observation.semantic_sha256
                != prepared_save.semantic_snapshot.sha256
            ):
                admission_changed = True
            else:
                admission_changed = False
                current.publication = publication
                # Close Save admission was published with the ProjectSession
                # state transition in the preceding composite critical section.
        if admission_changed:
            self._storage.discard_prepared(plan)
            raise WorkspaceInvariantError(
                "Prepared Close Save owner changed before admission"
            )
        return publication

    def _publish_pending_close_save(
        self,
        *,
        continuation_id: EntityId,
        pending: _PendingClose,
        publication: _PreparedClosePublication,
    ) -> WorkspaceLifecycleResult:
        plan = publication.storage
        prepared = publication.session
        with self._lock:
            current = self._pending_close.get(continuation_id)
            tab = next(
                (tab for tab in self._tabs if tab.tab_id == pending.decision.tab_id),
                None,
            )
            observation = (
                None if tab is None else self._tab_exit_observation_locked(tab)
            )
            owner_matches = (
                current is pending
                and current.claim_state is _PendingCloseClaimState.IN_FLIGHT
                and current.publication is publication
                and tab is not None
                and tab.session.session_id == pending.decision.session_id
                and observation is not None
                and observation.status is ProjectSessionStatus.SAVING
                and observation.operation_id == pending.decision.operation_id
                and observation.semantic_sha256
                == prepared.semantic_snapshot.sha256
            )
            plan_matches = owner_matches and self._close_save_plan_matches(
                tab=tab,
                prepared=prepared,
                plan=plan,
            )
        if not plan_matches:
            self._storage.discard_prepared(plan)
            error = ProjectSessionError(
                ProjectSessionErrorCode.PUBLICATION_PLAN_MISMATCH,
                "Close Save publication plan does not match its exact owner",
                "close_save_prepublication",
                pending.decision.operation_id,
                pending.decision.path,
            )
            with self._lock:
                failure = self._reject_prepublication_close_save_locked(
                    continuation_id=continuation_id,
                    pending=pending,
                    tab=tab,
                    prepared=prepared,
                    error=error,
                    expected_publication=publication,
                )
            return self._resolve_close_failure(failure)
        outcome = self._storage.publish_prepared(plan)
        if outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
            self._storage.discard_prepared(plan)
            with self._lock:
                tab = next(
                    (
                        tab
                        for tab in self._tabs
                        if tab.tab_id == pending.decision.tab_id
                    ),
                    None,
                )
                if outcome.error is None:
                    raise WorkspaceInvariantError(
                        "NOT_PUBLISHED Close Save outcome has no error"
                    )
                failure = self._reject_prepublication_close_save_locked(
                    continuation_id=continuation_id,
                    pending=pending,
                    tab=tab,
                    prepared=prepared,
                    error=outcome.error,
                    expected_publication=publication,
                )
            return self._resolve_close_failure(failure)
        if outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN:
            self._quarantine(pending.decision.operation_id, outcome)
        if not self._published_close_save_matches(
            pending=pending,
            publication=publication,
            outcome=outcome,
        ):
            self._quarantine(pending.decision.operation_id, outcome)
        with self._lock:
            current = self._pending_close.get(continuation_id)
            active_task = self._active_task_locked(tab)
            continue_preparing = active_task is not None
            try:
                accepted = tab.session._complete_close_save_state(
                    prepared,
                    succeeded=True,
                    continue_preparing=continue_preparing,
                )
            except Exception as error:
                self._quarantine(
                    pending.decision.operation_id,
                    (outcome, error),
                )
            accepted_state = (
                accepted.state
                if isinstance(accepted, _CompletedCloseState)
                else None
            )
            if (
                current is not pending
                or current.claim_state is not _PendingCloseClaimState.IN_FLIGHT
                or current.publication is not publication
                or tab not in self._tabs
                or not isinstance(accepted, _CompletedCloseState)
                or accepted.status is not ProjectSessionOperationStatus.COMMITTED
                or accepted.operation_id != pending.decision.operation_id
                or accepted_state is None
                or accepted_state.status
                is not (
                    ProjectSessionStatus.CLOSE_PREPARING
                    if continue_preparing
                    else ProjectSessionStatus.CLOSING
                )
                or accepted_state.operation_id != pending.decision.operation_id
                or accepted_state.session_revision
                != pending.decision.expected_session_revision + 2
                or accepted_state.semantic_snapshot.sha256
                != pending.decision.semantic_sha256
                or outcome.actual_target_identity is None
            ):
                self._quarantine(pending.decision.operation_id, outcome)
            tab.identity = outcome.actual_target_identity
            tab.tab_revision += 1
            accepted_tab_revision = tab.tab_revision
            del self._pending_close[continuation_id]
            self._revision += 1
            task_result = (
                self._install_close_task_decision_locked(
                    tab=tab,
                    operation_id=pending.decision.operation_id,
                    prepared=tab.session._refresh_close_preparation_state(
                        operation_id=pending.decision.operation_id,
                    ),
                )
                if continue_preparing
                else None
            )
            if continue_preparing and task_result is None:
                self._quarantine(pending.decision.operation_id, outcome)
        tab.session._resolve_close_completion(accepted)
        if task_result is not None:
            return task_result
        return self._commit_accepted_close(
            tab=tab,
            pending=pending,
            accepted=accepted,
            accepted_tab_revision=accepted_tab_revision,
        )

    def _reject_prepublication_close_save_locked(
        self,
        *,
        continuation_id: EntityId,
        pending: _PendingClose,
        tab: _Tab | None,
        prepared: _PreparedCloseSave,
        error: ProjectSessionError | ProjectStorageError,
        expected_publication: _PreparedClosePublication | None,
    ) -> _CloseFailureCommit:
        current = self._pending_close.get(continuation_id)
        if (
            current is not pending
            or current.claim_state is not _PendingCloseClaimState.IN_FLIGHT
            or current.publication is not expected_publication
            or tab is None
            or tab.session.session_id != pending.decision.session_id
        ):
            raise WorkspaceInvariantError(
                "Close Save ordinary failure lost its exact owner"
            )
        rejected = tab.session._complete_close_save_state(prepared, error=error)
        rejected_state = (
            rejected.state if isinstance(rejected, _CompletedCloseState) else None
        )
        if (
            not isinstance(rejected, _CompletedCloseState)
            or rejected.status is not ProjectSessionOperationStatus.REJECTED
            or rejected.operation_id != pending.decision.operation_id
            or rejected_state is None
            or rejected_state.status is not ProjectSessionStatus.READY
            or rejected_state.operation_id is not None
            or not rejected_state.dirty
            or rejected_state.session_revision
            != pending.decision.expected_session_revision + 2
        ):
            raise WorkspaceInvariantError(
                "Close Save ordinary failure result is inconsistent"
            )
        del self._pending_close[continuation_id]
        self._clear_lifecycle_operation_locked(
            operation_id=pending.decision.operation_id,
            tab_id=tab.tab_id,
        )
        tab.tab_revision += 1
        self._advance_waiting_exit_dependency_locked(
            tab_id=tab.tab_id,
            owner_operation_id=pending.decision.operation_id,
        )
        self._revision += 1
        return _CloseFailureCommit(
            session=tab.session,
            completion=rejected,
            workspace_state=self._observe_locked(),
            error=error,
        )

    @staticmethod
    def _resolve_close_failure(
        failure: _CloseFailureCommit,
    ) -> WorkspaceLifecycleResult:
        rejected = failure.session._resolve_close_completion(failure.completion)
        return WorkspaceLifecycleResult(
            WorkspaceLifecycleResultStatus.REJECTED,
            failure.completion.operation_id,
            failure.workspace_state,
            project_session_result=rejected,
            error=failure.error,
        )

    @staticmethod
    def _close_save_plan_matches(
        *,
        tab: _Tab,
        prepared: _PreparedCloseSave,
        plan: _PreparedProjectPublicationPlan,
    ) -> bool:
        return Workspace._publication_plan_matches(
            tab=tab,
            prepared=prepared,
            plan=plan,
            replace_existing=True,
        )

    @staticmethod
    def _publication_plan_matches(
        *,
        tab: _Tab,
        prepared: _PreparedSave | _PreparedCloseSave,
        plan: _PreparedProjectPublicationPlan,
        replace_existing: bool,
    ) -> bool:
        return (
            plan.operation_id == prepared.operation_id
            and plan.target == prepared.path
            and plan.replace_existing is replace_existing
            and plan.snapshot_sha256 == prepared.semantic_snapshot.sha256
            and plan.expected_target_identity is not None
            and _same_publication_identity(
                plan.expected_target_identity,
                tab.identity,
            )
        )

    @staticmethod
    def _published_close_save_matches(
        *,
        pending: _PendingClose,
        publication: _PreparedClosePublication,
        outcome,
    ) -> bool:
        plan = publication.storage
        return Workspace._published_publication_matches(
            operation_id=pending.decision.operation_id,
            prepared=publication.session,
            plan=plan,
            outcome=outcome,
        )

    @staticmethod
    def _published_publication_matches(
        *,
        operation_id: EntityId,
        prepared: _PreparedSave | _PreparedCloseSave,
        plan: _PreparedProjectPublicationPlan,
        outcome,
    ) -> bool:
        receipt = outcome.receipt
        identity = outcome.actual_target_identity
        expected = plan.expected_target_identity
        return (
            outcome.disposition is _ProjectPublicationDisposition.PUBLISHED
            and outcome.plan_id == plan.plan_id
            and plan.operation_id == prepared.operation_id == operation_id
            and plan.target == prepared.path
            and plan.snapshot_sha256 == prepared.semantic_snapshot.sha256
            and receipt is not None
            and receipt.operation_id == operation_id
            and receipt.target == plan.target
            and receipt.published_sha256 == plan.snapshot_sha256
            and receipt.replace_existing is plan.replace_existing
            and receipt.byte_count == plan.byte_count
            and identity is not None
            and identity.publication_path == plan.target
            and identity.exists
            and identity.is_regular_file
            and expected is not None
            and identity.location_key == expected.location_key
            and identity.volume_key == expected.volume_key
        )

    def _claim_pending_close(
        self, continuation: WorkspaceLifecycleContinuation
    ) -> tuple[_PendingClose | None, WorkspaceOperationError | None]:
        with self._lock:
            pending = self._pending_close.get(continuation.continuation_id)
            if pending is None:
                reason = "unknown"
            elif pending.continuation != continuation:
                reason = "mismatch"
            elif pending.claim_state is _PendingCloseClaimState.IN_FLIGHT:
                reason = "in_flight"
            else:
                pending.claim_state = _PendingCloseClaimState.IN_FLIGHT
                return pending, None
        return None, self._close_stale_error(
            continuation.operation_id,
            reason=reason,
        )

    def _restore_pending_close(
        self, continuation_id: EntityId, pending: _PendingClose
    ) -> None:
        with self._lock:
            current = self._pending_close.get(continuation_id)
            if (
                current is pending
                and current.claim_state is _PendingCloseClaimState.IN_FLIGHT
            ):
                current.claim_state = _PendingCloseClaimState.AVAILABLE

    def _cancel_pending_close(
        self,
        *,
        continuation_id: EntityId,
        pending: _PendingClose,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            current = self._pending_close.get(continuation_id)
            if (
                current is not pending
                or current.claim_state is not _PendingCloseClaimState.IN_FLIGHT
            ):
                raise WorkspaceInvariantError("Close continuation claim was lost")
            tab = next(
                (tab for tab in self._tabs if tab.tab_id == pending.decision.tab_id),
                None,
            )
            observation = (
                None if tab is None else self._tab_exit_observation_locked(tab)
            )
            if (
                tab is None
                or tab.session.session_id != pending.decision.session_id
                or tab.tab_revision != pending.decision.expected_tab_revision
                or tab.runtime_id != pending.decision.runtime_id
                or tab.runtime_revision
                != pending.decision.expected_runtime_revision
                or tab.runtime_generation
                != pending.decision.expected_runtime_generation
                or observation is None
                or observation.status is not ProjectSessionStatus.CLOSE_PREPARING
                or observation.operation_id != pending.decision.operation_id
                or observation.session_revision
                != pending.decision.expected_session_revision
                or observation.semantic_sha256 != pending.decision.semantic_sha256
                or observation.path != pending.decision.path
            ):
                current.claim_state = _PendingCloseClaimState.AVAILABLE
                error = self._close_stale_error(
                    pending.decision.operation_id,
                    reason="owner_mismatch",
                )
                inner = None
            else:
                completion = tab.session._cancel_close_state(pending.prepared)
                completed_state = (
                    completion.state
                    if isinstance(completion, _CompletedCloseState)
                    else None
                )
                if (
                    not isinstance(completion, _CompletedCloseState)
                    or completion.status
                    is not ProjectSessionOperationStatus.CANCELLED
                    or completion.operation_id != pending.decision.operation_id
                    or completed_state is None
                    or completed_state.status is not ProjectSessionStatus.READY
                    or completed_state.operation_id is not None
                    or completed_state.session_revision
                    != pending.decision.expected_session_revision + 1
                ):
                    raise WorkspaceInvariantError(
                        "Dirty Close cancellation result is inconsistent"
                    )
                tab.tab_revision += 1
                del self._pending_close[continuation_id]
                self._clear_lifecycle_operation_locked(
                    operation_id=pending.decision.operation_id,
                    tab_id=tab.tab_id,
                )
                self._advance_waiting_exit_dependency_locked(
                    tab_id=tab.tab_id,
                    owner_operation_id=pending.decision.operation_id,
                )
                self._revision += 1
                workspace_state = self._observe_locked()
                error = None
        if error is not None:
            return self._rejected(pending.decision.operation_id, error)
        inner = tab.session._resolve_close_completion(completion)
        return self._result_from_state(
            WorkspaceLifecycleResultStatus.CANCELLED,
            pending.decision.operation_id,
            workspace_state,
            project_session_result=inner,
        )

    def _discard_pending_close(
        self,
        *,
        continuation_id: EntityId,
        pending: _PendingClose,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            current = self._pending_close.get(continuation_id)
            if (
                current is not pending
                or current.claim_state is not _PendingCloseClaimState.IN_FLIGHT
            ):
                error = self._close_stale_error(
                    pending.decision.operation_id,
                    reason="owner_mismatch",
                )
                tab = None
            else:
                tab = next(
                    (
                        tab
                        for tab in self._tabs
                        if tab.tab_id == pending.decision.tab_id
                    ),
                    None,
                )
                observation = (
                    None if tab is None else self._tab_exit_observation_locked(tab)
                )
                if (
                    tab is None
                    or tab.session.session_id != pending.decision.session_id
                    or tab.tab_revision != pending.decision.expected_tab_revision
                    or tab.runtime_id != pending.decision.runtime_id
                    or tab.runtime_revision
                    != pending.decision.expected_runtime_revision
                    or tab.runtime_generation
                    != pending.decision.expected_runtime_generation
                    or observation is None
                    or observation.status is not ProjectSessionStatus.CLOSE_PREPARING
                    or observation.operation_id != pending.decision.operation_id
                    or observation.session_revision
                    != pending.decision.expected_session_revision
                    or observation.semantic_sha256
                    != pending.decision.semantic_sha256
                    or observation.path != pending.decision.path
                ):
                    current.claim_state = _PendingCloseClaimState.AVAILABLE
                    error = self._close_stale_error(
                        pending.decision.operation_id,
                        reason="owner_mismatch",
                    )
                else:
                    active_task = self._active_task_locked(tab)
                    if active_task is not None:
                        del self._pending_close[continuation_id]
                        task_result = self._install_close_task_decision_locked(
                            tab=tab,
                            operation_id=pending.decision.operation_id,
                            prepared=pending.prepared,
                        )
                        if task_result is None:
                            raise WorkspaceInvariantError(
                                "Active Close task disappeared during decision publication"
                            )
                        accepted = None
                        accepted_tab_revision = None
                        error = None
                    else:
                        task_result = None
                        accepted = tab.session._begin_close_state(pending.prepared)
                    accepted_state = (
                        accepted.state
                        if isinstance(accepted, _CompletedCloseState)
                        else None
                    )
                    if task_result is None and (
                        not isinstance(accepted, _CompletedCloseState)
                        or accepted.status
                        is not ProjectSessionOperationStatus.COMMITTED
                        or accepted.operation_id != pending.decision.operation_id
                        or accepted_state is None
                        or accepted_state.status is not ProjectSessionStatus.CLOSING
                        or accepted_state.operation_id
                        != pending.decision.operation_id
                        or accepted_state.session_revision
                        != pending.decision.expected_session_revision + 1
                    ):
                        raise WorkspaceInvariantError(
                            "Dirty Close acceptance result is inconsistent"
                        )
                    if task_result is None:
                        tab.tab_revision += 1
                        accepted_tab_revision = tab.tab_revision
                        del self._pending_close[continuation_id]
                        self._revision += 1
                        error = None
        if error is not None:
            return self._rejected(pending.decision.operation_id, error)
        if tab is None:
            raise WorkspaceInvariantError("Dirty Close acceptance lost its tab")
        if task_result is not None:
            return task_result
        tab.session._resolve_close_completion(accepted)
        return self._commit_accepted_close(
            tab=tab,
            pending=pending,
            accepted=accepted,
            accepted_tab_revision=accepted_tab_revision,
        )

    def _commit_accepted_close(
        self,
        *,
        tab: _Tab,
        pending: _PendingClose | None = None,
        clean: _CleanCloseAcceptance | None = None,
        accepted: _CompletedCloseState,
        accepted_tab_revision: int,
    ) -> WorkspaceLifecycleResult:
        if (pending is None) == (clean is None):
            raise TypeError("exactly one accepted Close evidence must be supplied")
        if pending is not None:
            operation_id = pending.decision.operation_id
            tab_id = pending.decision.tab_id
            session_id = pending.decision.session_id
            runtime_id = pending.decision.runtime_id
            runtime_revision = pending.decision.expected_runtime_revision
            runtime_generation = pending.decision.expected_runtime_generation
            path = pending.decision.path
            semantic_sha256 = pending.decision.semantic_sha256
        else:
            if clean is None:
                raise AssertionError("clean Close evidence is missing")
            operation_id = clean.operation_id
            tab_id = clean.tab_id
            session_id = clean.session_id
            runtime_id = clean.runtime_id
            runtime_revision = clean.runtime_revision
            runtime_generation = clean.runtime_generation
            path = clean.path
            semantic_sha256 = clean.semantic_sha256
        progress = _CloseTeardownProgress(
            operation_id=operation_id,
            tab=tab,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_revision=runtime_revision,
            runtime_generation=runtime_generation,
            path=path,
            semantic_sha256=semantic_sha256,
            accepted=accepted,
            accepted_tab_revision=accepted_tab_revision,
        )
        with self._lock:
            existing = self._close_teardown.get(operation_id)
            if existing is None:
                self._validate_close_teardown_locked(progress)
                self._close_teardown[operation_id] = progress
            elif (
                existing.tab is not tab
                or existing.session_id != session_id
                or existing.runtime_id != runtime_id
                or existing.runtime_revision != runtime_revision
                or existing.runtime_generation != runtime_generation
                or existing.path != path
                or existing.semantic_sha256 != semantic_sha256
                or existing.accepted is not accepted
                or existing.accepted_tab_revision != accepted_tab_revision
            ):
                raise WorkspaceInvariantError(
                    "Close teardown progress changed owner evidence"
                )
            else:
                progress = existing
        return self._resume_close_teardown(progress)

    def _validate_close_teardown_locked(
        self,
        progress: _CloseTeardownProgress,
    ) -> None:
        tab = progress.tab
        accepted = progress.accepted
        accepted_state = accepted.state
        observation = self._tab_exit_observation_locked(tab)
        if (
            tab not in self._tabs
            or not isinstance(accepted, _CompletedCloseState)
            or accepted.status is not ProjectSessionOperationStatus.COMMITTED
            or accepted.operation_id != progress.operation_id
            or accepted_state is None
            or accepted_state.status is not ProjectSessionStatus.CLOSING
            or accepted_state.operation_id != progress.operation_id
            or accepted_state.path != progress.path
            or accepted_state.semantic_snapshot.sha256
            != progress.semantic_sha256
            or tab.session.session_id != progress.session_id
            or isinstance(progress.accepted_tab_revision, bool)
            or not isinstance(progress.accepted_tab_revision, int)
            or progress.accepted_tab_revision < 0
            or tab.tab_revision != progress.accepted_tab_revision
            or tab.runtime_id != progress.runtime_id
            or tab.runtime_revision != progress.runtime_revision
            or tab.runtime_generation != progress.runtime_generation
            or observation.status is not ProjectSessionStatus.CLOSING
            or observation.operation_id != progress.operation_id
            or observation.session_revision != accepted_state.session_revision
            or observation.path != progress.path
            or observation.semantic_sha256 != progress.semantic_sha256
        ):
            raise WorkspaceInvariantError("Accepted Close owner is inconsistent")

    def _resume_close_teardown(
        self,
        progress: _CloseTeardownProgress,
    ) -> WorkspaceLifecycleResult:
        tab = progress.tab
        if not progress.preview_completed:
            preview_teardown = tab.preview_teardown
            try:
                if preview_teardown is not None:
                    preview_teardown.teardown_preview()
            except BaseException as error:
                self._record_teardown_failure(
                    operation_id=progress.operation_id,
                    tab=tab,
                    error=error,
                )
                raise
            with self._lock:
                exact = self._close_teardown.get(progress.operation_id)
                if exact is not progress:
                    raise WorkspaceInvariantError(
                        "Close teardown lost its exact operation"
                    )
                progress.preview_completed = True
        accepted = progress.accepted
        accepted_state = accepted.state
        with self._lock:
            self._validate_close_teardown_locked(progress)
            index = next(
                (
                    index
                    for index, current in enumerate(self._tabs)
                    if current is tab
                ),
                None,
            )
            if index is None:
                raise WorkspaceInvariantError(
                    "Accepted Close tab disappeared before terminal commit"
                )
            observation = self._tab_exit_observation_locked(tab)
            if (
                not isinstance(accepted, _CompletedCloseState)
                or accepted.status is not ProjectSessionOperationStatus.COMMITTED
                or accepted.operation_id != progress.operation_id
                or accepted_state is None
                or accepted_state.status is not ProjectSessionStatus.CLOSING
                or accepted_state.operation_id != progress.operation_id
                or accepted_state.path != progress.path
                or accepted_state.semantic_snapshot.sha256
                != progress.semantic_sha256
                or observation.status is not ProjectSessionStatus.CLOSING
                or observation.operation_id != progress.operation_id
                or observation.session_revision
                != accepted_state.session_revision
                or observation.path != progress.path
                or observation.semantic_sha256 != progress.semantic_sha256
            ):
                raise WorkspaceInvariantError(
                    "Accepted Close owner is inconsistent"
                )
            terminal_completion = tab.session._commit_close_state(
                operation_id=progress.operation_id
            )
            terminal_observation = (
                terminal_completion.terminal_observation
                if isinstance(terminal_completion, _CompletedCloseState)
                else None
            )
            if (
                not isinstance(terminal_completion, _CompletedCloseState)
                or terminal_completion.status
                is not ProjectSessionOperationStatus.COMMITTED
                or terminal_completion.operation_id != progress.operation_id
                or terminal_observation is None
                or terminal_observation.state.status
                is not ProjectSessionStatus.CLOSED
                or terminal_observation.state.operation_id
                != progress.operation_id
                or terminal_observation.state.session_id != progress.session_id
                or terminal_observation.state.session_revision
                != accepted_state.session_revision + 1
                or terminal_observation.state.path != progress.path
                or terminal_observation.project is not None
                or terminal_observation.semantic_snapshot is not None
            ):
                raise WorkspaceInvariantError(
                    "Accepted Close terminal result is inconsistent"
                )
            tab.tab_revision += 1
            self._clear_lifecycle_operation_locked(
                operation_id=progress.operation_id,
                tab_id=tab.tab_id,
            )
            del self._close_teardown[progress.operation_id]
            if (
                self._operation_error is not None
                and self._operation_error.operation_id == progress.operation_id
            ):
                self._operation_error = None
            del self._tabs[index]
            if self._current_tab_id == tab.tab_id:
                self._current_tab_id = (
                    self._tabs[min(index, len(self._tabs) - 1)].tab_id
                    if self._tabs
                    else None
                )
            exit_operation_id = self._advance_waiting_exit_dependency_locked(
                tab_id=tab.tab_id,
                owner_operation_id=progress.operation_id,
            )
            self._revision += 1
            workspace_state = self._observe_locked()
        terminal = tab.session._resolve_close_completion(terminal_completion)
        if exit_operation_id is not None:
            self._complete_exit(exit_operation_id)
        return self._result_from_state(
            WorkspaceLifecycleResultStatus.COMMITTED,
            progress.operation_id,
            workspace_state,
            project_session_result=terminal,
        )

    def _retry_close_teardown(
        self,
        *,
        operation_id: EntityId,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            progress = self._close_teardown.get(operation_id)
            if (
                progress is None
                or progress.tab.tab_id != tab_id
                or progress.session_id != session_id
                or progress.runtime_id != runtime_id
                or progress.runtime_generation != runtime_generation
            ):
                error = self._operation_error_value(
                    WorkspaceOperationErrorCode.OPERATION_STALE,
                    "Close teardown retry is stale",
                    WorkspaceOperationPhase.TEARING_DOWN,
                    operation_id=operation_id,
                    tab_id=tab_id,
                    session_id=session_id,
                    runtime_id=runtime_id,
                    details={"reason": "teardown_owner_mismatch"},
                )
            else:
                error = None
        if error is not None:
            return self._rejected(operation_id, error)
        if progress is None:
            raise WorkspaceInvariantError("Close teardown retry lost its progress")
        return self._resume_close_teardown(progress)

    def _record_teardown_failure(
        self,
        *,
        operation_id: EntityId,
        tab: _Tab | None,
        error: BaseException,
    ) -> None:
        with self._lock:
            operation_error = self._operation_error_value(
                WorkspaceOperationErrorCode.CLOSE_BLOCKED,
                "Preview teardown did not complete",
                WorkspaceOperationPhase.TEARING_DOWN,
                operation_id=operation_id,
                tab_id=None if tab is None else tab.tab_id,
                session_id=None if tab is None else tab.session.session_id,
                runtime_id=None if tab is None else tab.runtime_id,
                cause_code=type(error).__name__,
                details={"reason": "preview_teardown_failed"},
            )
            if self._operation_error != operation_error:
                self._operation_error = operation_error
                self._revision += 1

    def _close_stale_error(
        self, operation_id: EntityId, *, reason: str
    ) -> WorkspaceOperationError:
        return self._operation_error_value(
            WorkspaceOperationErrorCode.OPERATION_STALE,
            "Close continuation is stale",
            WorkspaceOperationPhase.PREPARING,
            operation_id=operation_id,
            details={"reason": reason},
        )

    def _commit_clean_close(
        self,
        tab: _Tab,
        operation_id: EntityId,
        prepared: _PreparedClose,
    ) -> WorkspaceLifecycleResult:
        if not isinstance(prepared, _PreparedClose):
            raise TypeError("prepared must be a _PreparedClose")
        with self._lock:
            if tab not in self._tabs:
                raise WorkspaceInvariantError(
                    "Prepared clean Close tab disappeared before acceptance"
                )
            observation = self._tab_exit_observation_locked(tab)
            if (
                prepared.operation_id != operation_id
                or prepared.session_id != tab.session.session_id
                or observation.status is not ProjectSessionStatus.CLOSE_PREPARING
                or observation.operation_id != operation_id
            ):
                raise WorkspaceInvariantError(
                    "Prepared clean Close observation is inconsistent"
                )
            clean = _CleanCloseAcceptance(
                operation_id=operation_id,
                tab_id=tab.tab_id,
                session_id=tab.session.session_id,
                runtime_id=tab.runtime_id,
                runtime_revision=tab.runtime_revision,
                runtime_generation=tab.runtime_generation,
                path=observation.path,
                semantic_sha256=observation.semantic_sha256,
            )
            tab.tab_revision += 1
            self._revision += 1
            accepted = tab.session._begin_close_state(prepared)
            accepted_state = (
                accepted.state
                if isinstance(accepted, _CompletedCloseState)
                else None
            )
            if (
                not isinstance(accepted, _CompletedCloseState)
                or accepted.status is not ProjectSessionOperationStatus.COMMITTED
                or accepted.operation_id != operation_id
                or accepted_state is None
                or accepted_state.status is not ProjectSessionStatus.CLOSING
                or accepted_state.operation_id != operation_id
                or accepted_state.session_revision
                != observation.session_revision + 1
            ):
                raise WorkspaceInvariantError(
                    "Clean Close acceptance result is inconsistent"
                )
            tab.tab_revision += 1
            accepted_tab_revision = tab.tab_revision
            self._revision += 1
        tab.session._resolve_close_completion(accepted)
        return self._commit_accepted_close(
            tab=tab,
            clean=clean,
            accepted=accepted,
            accepted_tab_revision=accepted_tab_revision,
        )

    def exit_workspace(
        self, request: ExitWorkspaceRequest
    ) -> WorkspaceLifecycleResult:
        if not isinstance(request, ExitWorkspaceRequest):
            raise TypeError("request must be an ExitWorkspaceRequest")
        operation_id = self._identity_factory("exit")
        try:
            with self._lock:
                self._admit_workspace(request.expected_workspace_revision)
                observations, frozen = self._observe_exit_tabs_locked()
                if not observations:
                    self._exit_journal = _ExitProgressJournal(
                        operation_id=operation_id,
                        completed_save_tab_ids=set(),
                        discard_tab_ids=set(),
                        result_status=WorkspaceLifecycleResultStatus.COMMITTED,
                        pending_kind=None,
                        operation_phase=None,
                        decision=None,
                        continuation=None,
                    )
                    self._status = WorkspaceStatus.CLOSED
                    self._revision += 1
                    return WorkspaceLifecycleResult(
                        WorkspaceLifecycleResultStatus.COMMITTED,
                        operation_id,
                        self._observe_locked(),
                    )
                needs_decision = bool(observations) and any(
                    tab.is_dirty
                    or tab.lifecycle_dependency is not None
                    or tab.tasks
                    for tab in observations
                )
                if needs_decision:
                    decision = ExitAggregateDecision(
                        decision_id=self._identity_factory("decision"),
                        operation_id=operation_id,
                        workspace_id=self._workspace_id,
                        tabs=observations,
                    )
                    continuation = WorkspaceLifecycleContinuation(
                        continuation_id=self._identity_factory("continuation"),
                        kind=WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
                        operation_id=operation_id,
                        decision_id=decision.decision_id,
                        workspace_id=self._workspace_id,
                    )
                    pending = _PendingExit(decision, continuation, frozen)
                    self._pending_exit[continuation.continuation_id] = pending
                    self._exit_journal = _ExitProgressJournal(
                        operation_id=operation_id,
                        completed_save_tab_ids=set(),
                        discard_tab_ids=set(),
                        result_status=WorkspaceLifecycleResultStatus.PENDING,
                        pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
                        operation_phase=WorkspaceOperationPhase.WAITING_FOR_DECISION,
                        decision=decision,
                        continuation=continuation,
                    )
                    self._status = WorkspaceStatus.EXIT_PREPARING
                    self._revision += 1
                    return WorkspaceLifecycleResult(
                        WorkspaceLifecycleResultStatus.PENDING,
                        operation_id,
                        self._observe_locked(),
                        pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
                        decision=decision,
                        continuation=continuation,
                    )
                self._exit_journal = _ExitProgressJournal(
                    operation_id=operation_id,
                    completed_save_tab_ids=set(),
                    discard_tab_ids=set(),
                    result_status=WorkspaceLifecycleResultStatus.PENDING,
                    pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
                    operation_phase=WorkspaceOperationPhase.TEARING_DOWN,
                    decision=None,
                    continuation=None,
                )
                self._status = WorkspaceStatus.EXITING
                self._revision += 1
                accepted = WorkspaceLifecycleResult(
                    WorkspaceLifecycleResultStatus.PENDING,
                    operation_id,
                    self._observe_locked(),
                    pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
                )
            self._complete_exit(operation_id)
            return accepted
        except WorkspaceOperationError as error:
            return self._rejected(
                error.operation_id if error.operation_id is not None else operation_id,
                error,
            )

    def _continue_exit(
        self,
        request: ContinueWorkspaceLifecycleRequest,
    ) -> WorkspaceLifecycleResult:
        continuation = request.continuation
        if request.cancel:
            with self._lock:
                pending = self._pending_exit.get(continuation.continuation_id)
                if pending is None:
                    error = self._exit_plan_stale_error(
                        continuation.operation_id,
                        reason="unknown_continuation",
                    )
                elif pending.continuation != continuation:
                    error = self._exit_plan_stale_error(
                        pending.decision.operation_id,
                        reason="continuation_mismatch",
                    )
                elif (
                    self._status is not WorkspaceStatus.EXIT_PREPARING
                    or pending.claim_state is not _PendingExitClaimState.AVAILABLE
                ):
                    error = self._exit_plan_stale_error(
                        pending.decision.operation_id,
                        reason=(
                            "in_flight"
                            if pending.claim_state is _PendingExitClaimState.CLAIMED
                            else "consumed"
                        ),
                    )
                else:
                    operation_id = pending.decision.operation_id
                    journal = self._exit_journal
                    if (
                        pending.return_only
                        and journal is not None
                        and journal.operation_id == operation_id
                        and journal.current_save_operation_id is not None
                    ):
                        pending.claim_state = _PendingExitClaimState.CLAIMED
                        journal.pending_kind = (
                            WorkspaceLifecyclePendingKind.CHILD_TERMINAL
                        )
                        journal.decision = None
                        journal.continuation = None
                        journal.continuation_claimed = True
                        self._revision += 1
                        pending_result = WorkspaceLifecycleResult(
                            WorkspaceLifecycleResultStatus.PENDING,
                            operation_id,
                            self._observe_locked(),
                            pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
                        )
                    else:
                        pending_result = None
                        cancelled = self._commit_exit_return_locked(operation_id)
                    error = None
            if error is not None:
                return self._rejected(continuation.operation_id, error)
            if pending_result is not None:
                return pending_result
            return cancelled
        if request.exit_plan is None:
            return self._rejected(
                continuation.operation_id,
                self._exit_plan_stale_error(
                    continuation.operation_id,
                    reason="missing_exit_plan",
                ),
            )
        return self._continue_exit_plan(continuation, request.exit_plan)

    def _commit_exit_return_locked(
        self,
        operation_id: EntityId,
    ) -> WorkspaceLifecycleResult:
        journal = self._exit_journal
        if journal is None or journal.operation_id != operation_id:
            raise WorkspaceInvariantError("Exit Return lost its progress journal")
        completion = journal.completion
        for token_id, pending in tuple(self._pending_exit.items()):
            if pending.decision.operation_id == operation_id:
                pending.claim_state = _PendingExitClaimState.CONSUMED
                del self._pending_exit[token_id]
        self._exit_journal = None
        self._status = WorkspaceStatus.ACTIVE
        self._revision += 1
        result = WorkspaceLifecycleResult(
            WorkspaceLifecycleResultStatus.CANCELLED,
            operation_id,
            self._observe_locked(),
        )
        if completion is not None:
            completion.result = result
        return result

    def _continue_exit_plan(
        self,
        continuation: WorkspaceLifecycleContinuation,
        plan: ExitWorkspacePlan,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            pending = self._pending_exit.get(continuation.continuation_id)
            if pending is not None and pending.return_only:
                return self._rejected(
                    continuation.operation_id,
                    self._exit_plan_stale_error(
                        continuation.operation_id,
                        reason="return_only_continuation",
                    ),
                )
        claimed, error = self._claim_pending_exit_plan(continuation, plan)
        if error is not None:
            if dict(error.details).get("reason") == "owner_observation_changed":
                return self._replace_stale_exit_decision(continuation)
            return self._rejected(continuation.operation_id, error)
        if claimed is None:
            raise WorkspaceInvariantError("Exit plan claim returned no plan")
        for item in claimed.plan.tab_items:
            if item.decision is ExitTabDecision.DISCARD:
                continue
            with self._lock:
                if claimed.completion.result is not None:
                    return claimed.completion.result
            result = self._execute_exit_save(
                continuation=continuation,
                claimed=claimed,
                item=item,
            )
            if result is not None:
                return result
        with self._lock:
            resolved = self._claimed_plan_external_resolution_locked(claimed)
            if resolved is not None:
                return resolved
        wait_tasks = tuple(
            item
            for item in claimed.plan.task_items
            if item.action is ExitTaskAction.WAIT
        )
        if claimed.plan.lifecycle_items or wait_tasks:
            with self._lock:
                still_waiting = self._exit_execution_has_dependencies_locked()
            if still_waiting:
                return self._wait_for_exit_dependencies(continuation, claimed)
        return self._accept_and_complete_exit(continuation, claimed)

    def _replace_stale_exit_decision(
        self,
        continuation: WorkspaceLifecycleContinuation,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            pending = self._pending_exit.get(continuation.continuation_id)
            if (
                pending is None
                or pending.continuation != continuation
                or pending.claim_state is not _PendingExitClaimState.CONSUMED
                or self._status is not WorkspaceStatus.EXIT_PREPARING
            ):
                return self._rejected(
                    continuation.operation_id,
                    self._exit_plan_stale_error(
                        continuation.operation_id,
                        reason="consumed",
                    ),
                )
            replacement = self._install_exit_replacement_locked(
                operation_id=pending.decision.operation_id,
            )
            if replacement is None:
                self._status = WorkspaceStatus.EXITING
                operation_id = pending.decision.operation_id
            else:
                decision, next_continuation = replacement
                return WorkspaceLifecycleResult(
                    WorkspaceLifecycleResultStatus.PENDING,
                    decision.operation_id,
                    self._observe_locked(),
                    pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
                    decision=decision,
                    continuation=next_continuation,
                )
        return self._complete_exit(operation_id)

    def _execute_exit_save(
        self,
        *,
        continuation: WorkspaceLifecycleContinuation,
        claimed: _ClaimedExitPlan,
        item: ExitTabPlanItem,
    ) -> WorkspaceLifecycleResult | None:
        frozen = next(
            tab for tab in claimed.decision.tabs if tab.tab_id == item.tab_id
        )
        with self._lock:
            resolved = self._claimed_plan_external_resolution_locked(claimed)
            if resolved is not None:
                return resolved
            pending = self._claimed_exit_locked(continuation, claimed)
            tab = self._tab(item.tab_id)
            if tab.session.session_id != item.session_id:
                self._quarantine(claimed.decision.operation_id, item)
            child_operation_id = self._identity_factory("exit-save")
        candidate = tab.session._freeze_save_candidate(
            operation_id=child_operation_id
        )
        if isinstance(candidate, ProjectSessionOperationResult):
            return self._finish_exit_save_failure(
                continuation=continuation,
                claimed=claimed,
                tab=tab,
                frozen=frozen,
                inner=candidate,
                error=candidate.error,
                admitted=False,
            )
        with self._lock:
            resolved = self._claimed_plan_external_resolution_locked(claimed)
            if resolved is not None:
                return resolved
            pending = self._claimed_exit_locked(continuation, claimed)
            if tab not in self._tabs or tab.session.session_id != item.session_id:
                self._quarantine(claimed.decision.operation_id, candidate)
            admission = tab.session._admit_frozen_save(candidate)
            if isinstance(admission, _PreparedSave):
                self._register_lifecycle_operation_locked(
                    operation_id=child_operation_id,
                    operation_kind=WorkspaceOperationKind.SAVE_PROJECT,
                    tab=tab,
                )
                journal = self._exit_journal
                if (
                    journal is None
                    or journal.operation_id != claimed.decision.operation_id
                ):
                    raise WorkspaceInvariantError("Exit progress journal is missing")
                journal.current_save_operation_id = child_operation_id
                journal.current_save_tab_id = tab.tab_id
                journal.pending_kind = WorkspaceLifecyclePendingKind.EXIT_EXECUTION
                journal.operation_phase = WorkspaceOperationPhase.PREPARING
                journal.decision = None
                journal.continuation = claimed.execution_continuation
                journal.continuation_claimed = False
                tab.tab_revision += 1
                self._revision += 1
        prepared = tab.session._resolve_save_admission(admission)
        if isinstance(prepared, ProjectSessionOperationResult):
            return self._finish_exit_save_failure(
                continuation=continuation,
                claimed=claimed,
                tab=tab,
                frozen=frozen,
                inner=prepared,
                error=prepared.error,
                admitted=False,
            )
        try:
            storage_plan = self._storage.prepare_publication(
                _PrepareProjectPublicationRequest(
                    prepared.operation_id,
                    prepared.project,
                    prepared.semantic_snapshot,
                    prepared.path,
                    True,
                )
            )
        except ProjectStorageError as storage_error:
            return self._finish_exit_save_failure(
                continuation=continuation,
                claimed=claimed,
                tab=tab,
                frozen=frozen,
                inner=None,
                error=storage_error,
                prepared=prepared,
                admitted=True,
            )
        with self._lock:
            pending = self._claimed_exit_locked(continuation, claimed)
            journal = self._exit_journal
            plan_matches = self._exit_save_owner_matches_locked(
                tab=tab,
                prepared=prepared,
                claimed=claimed,
            ) and self._publication_plan_matches(
                tab=tab,
                prepared=prepared,
                plan=storage_plan,
                replace_existing=True,
            )
            if plan_matches:
                journal.operation_phase = WorkspaceOperationPhase.PUBLISHING
                if pending.claim_state is _PendingExitClaimState.CLAIMED:
                    journal.pending_kind = (
                        WorkspaceLifecyclePendingKind.CHILD_TERMINAL
                    )
                    journal.continuation = None
                    journal.continuation_claimed = True
                else:
                    journal.pending_kind = (
                        WorkspaceLifecyclePendingKind.EXIT_EXECUTION
                    )
                    journal.continuation = claimed.execution_continuation
                    journal.continuation_claimed = False
                self._revision += 1
        if not plan_matches:
            self._storage.discard_prepared(storage_plan)
            mismatch = ProjectSessionError(
                ProjectSessionErrorCode.PUBLICATION_PLAN_MISMATCH,
                "Exit Save publication plan does not match its exact owner",
                "exit_save_prepublication",
                prepared.operation_id,
                prepared.path,
            )
            return self._finish_exit_save_failure(
                continuation=continuation,
                claimed=claimed,
                tab=tab,
                frozen=frozen,
                inner=None,
                error=mismatch,
                prepared=prepared,
                admitted=True,
            )
        outcome = self._storage.publish_prepared(storage_plan)
        if outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
            self._storage.discard_prepared(storage_plan)
        if outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN:
            self._quarantine(prepared.operation_id, outcome)
        if outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
            return self._finish_exit_save_failure(
                continuation=continuation,
                claimed=claimed,
                tab=tab,
                frozen=frozen,
                inner=None,
                error=outcome.error,
                prepared=prepared,
                admitted=True,
            )
        actual = outcome.actual_target_identity
        if actual is None:
            self._quarantine(prepared.operation_id, outcome)
        with self._lock:
            journal = self._exit_journal
            if not self._exit_save_owner_matches_locked(
                tab=tab,
                prepared=prepared,
                claimed=claimed,
            ) or not self._publication_plan_matches(
                tab=tab,
                prepared=prepared,
                plan=storage_plan,
                replace_existing=True,
            ) or not self._published_publication_matches(
                operation_id=prepared.operation_id,
                prepared=prepared,
                plan=storage_plan,
                outcome=outcome,
            ):
                self._quarantine(prepared.operation_id, outcome)
            other_owner = next(
                (
                    current
                    for current in self._tabs
                    if current is not tab
                    and _identities_overlap(actual, current.identity)
                ),
                None,
            )
            if other_owner is not None:
                self._quarantine(prepared.operation_id, outcome)
            try:
                completion = tab.session._complete_save_state(
                    prepared,
                    succeeded=True,
                )
            except RuntimeError:
                self._quarantine(prepared.operation_id, outcome)
            if not isinstance(completion, _CompletedSaveState):
                self._quarantine(prepared.operation_id, completion)
            tab.identity = actual
            self._clear_lifecycle_operation_locked(
                operation_id=prepared.operation_id,
                tab_id=tab.tab_id,
            )
            journal.completed_save_tab_ids.add(tab.tab_id)
            journal.planned_save_tab_ids.discard(tab.tab_id)
            journal.discard_tab_ids.discard(tab.tab_id)
            journal.current_save_operation_id = None
            journal.current_save_tab_id = None
            tab.tab_revision += 1
            if journal.quarantined:
                self._revision += 1
                terminal_result = None
                quarantined = True
            else:
                pending = self._claimed_exit_locked(continuation, claimed)
                quarantined = False
                if pending.claim_state is _PendingExitClaimState.CLAIMED:
                    terminal_result = self._commit_exit_return_locked(
                        claimed.decision.operation_id
                    )
                elif self._exit_execution_requires_replacement_locked(journal):
                    pending.claim_state = _PendingExitClaimState.CONSUMED
                    journal.discard_tab_ids.clear()
                    journal.planned_save_tab_ids.clear()
                    replacement = self._install_exit_replacement_locked(
                        operation_id=claimed.decision.operation_id,
                    )
                    if replacement is None:
                        raise WorkspaceInvariantError(
                            "changed Exit dependencies produced no replacement"
                        )
                    decision, next_continuation = replacement
                    self._revision += 1
                    terminal_result = WorkspaceLifecycleResult(
                        WorkspaceLifecycleResultStatus.PENDING,
                        claimed.decision.operation_id,
                        self._observe_locked(),
                        pending_kind=(
                            WorkspaceLifecyclePendingKind.DECISION_REQUIRED
                        ),
                        decision=decision,
                        continuation=next_continuation,
                    )
                elif (
                    not journal.planned_save_tab_ids
                    and self._exit_execution_has_dependencies_locked()
                ):
                    journal.pending_kind = (
                        WorkspaceLifecyclePendingKind.CHILD_TERMINAL
                    )
                    journal.operation_phase = WorkspaceOperationPhase.WAITING_FOR_TASK
                    journal.decision = None
                    journal.continuation = claimed.execution_continuation
                    journal.continuation_claimed = False
                    self._revision += 1
                    terminal_result = WorkspaceLifecycleResult(
                        WorkspaceLifecycleResultStatus.PENDING,
                        claimed.decision.operation_id,
                        self._observe_locked(),
                        pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
                        continuation=claimed.execution_continuation,
                    )
                else:
                    journal.pending_kind = (
                        WorkspaceLifecyclePendingKind.EXIT_EXECUTION
                    )
                    journal.operation_phase = WorkspaceOperationPhase.PREPARING
                    journal.decision = None
                    journal.continuation = claimed.execution_continuation
                    journal.continuation_claimed = False
                    self._revision += 1
                    terminal_result = None
        tab.session._resolve_save_completion(completion)
        if quarantined:
            raise WorkspaceInvariantError(
                "Exit-owned Save completed after Workspace quarantine"
            )
        return terminal_result

    def _exit_save_owner_matches_locked(
        self,
        *,
        tab: _Tab,
        prepared: _PreparedSave,
        claimed: _ClaimedExitPlan,
    ) -> bool:
        journal = self._exit_journal
        correlation = self._lifecycle_operations.get(tab.tab_id)
        if tab not in self._tabs or tab.exit_terminal_observation is not None:
            return False
        observation = tab.session._observe_exit()
        return (
            journal is not None
            and journal.operation_id == claimed.decision.operation_id
            and journal.current_save_operation_id == prepared.operation_id
            and journal.current_save_tab_id == tab.tab_id
            and tab.session.session_id == prepared.session_id
            and correlation is not None
            and correlation.operation_id == prepared.operation_id
            and correlation.operation_kind is WorkspaceOperationKind.SAVE_PROJECT
            and correlation.tab_id == tab.tab_id
            and correlation.session_id == prepared.session_id
            and observation.session_id == prepared.session_id
            and observation.status is ProjectSessionStatus.SAVING
            and observation.operation_id == prepared.operation_id
            and observation.project_revision == prepared.project_revision
            and observation.semantic_sha256 == prepared.semantic_snapshot.sha256
            and observation.path == prepared.path
        )

    def _claimed_plan_external_resolution_locked(
        self,
        claimed: _ClaimedExitPlan,
    ) -> WorkspaceLifecycleResult | None:
        if claimed.completion.result is not None:
            return claimed.completion.result
        journal = self._exit_journal
        if journal is None or journal.operation_id != claimed.decision.operation_id:
            return None
        if journal.quarantined:
            raise WorkspaceInvariantError("Exit plan entered Workspace quarantine")
        if (
            self._status is WorkspaceStatus.EXIT_PREPARING
            and journal.pending_kind
            is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
        ):
            return WorkspaceLifecycleResult(
                WorkspaceLifecycleResultStatus.PENDING,
                journal.operation_id,
                self._observe_locked(),
                pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
                decision=journal.decision,
                continuation=journal.continuation,
            )
        if (
            self._status is WorkspaceStatus.EXIT_PREPARING
            and journal.pending_kind is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
            and journal.operation_phase is WorkspaceOperationPhase.WAITING_FOR_TASK
        ):
            return WorkspaceLifecycleResult(
                WorkspaceLifecycleResultStatus.PENDING,
                journal.operation_id,
                self._observe_locked(),
                pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
                continuation=journal.continuation,
            )
        if self._status is WorkspaceStatus.EXITING:
            return WorkspaceLifecycleResult(
                WorkspaceLifecycleResultStatus.PENDING,
                journal.operation_id,
                self._observe_locked(),
                pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
            )
        if self._status is WorkspaceStatus.CLOSED:
            return WorkspaceLifecycleResult(
                WorkspaceLifecycleResultStatus.COMMITTED,
                journal.operation_id,
                self._observe_locked(),
            )
        return None

    def _exit_execution_requires_replacement_locked(
        self,
        journal: _ExitProgressJournal,
    ) -> bool:
        observations, _ = self._observe_exit_tabs_locked()
        return any(
            tab.is_dirty
            and tab.lifecycle_dependency is None
            and tab.tab_id not in journal.completed_save_tab_ids
            and tab.tab_id not in journal.discard_tab_ids
            and tab.tab_id not in journal.planned_save_tab_ids
            for tab in observations
        )

    def _exit_execution_has_dependencies_locked(self) -> bool:
        observations, _ = self._observe_exit_tabs_locked()
        return any(
            tab.lifecycle_dependency is not None or bool(tab.tasks)
            for tab in observations
        )

    def _finish_exit_save_failure(
        self,
        *,
        continuation: WorkspaceLifecycleContinuation,
        claimed: _ClaimedExitPlan,
        tab: _Tab,
        frozen: ExitTabObservation,
        inner: ProjectSessionOperationResult | None,
        error: ProjectSessionError | ProjectStorageError | None,
        admitted: bool,
        prepared: _PreparedSave | None = None,
    ) -> WorkspaceLifecycleResult:
        if not isinstance(error, (ProjectSessionError, ProjectStorageError)):
            raise WorkspaceInvariantError("Exit Save failure lacks a typed error")
        completion: _CompletedSaveState | None = None
        with self._lock:
            journal = self._exit_journal
            if journal is None or journal.operation_id != claimed.decision.operation_id:
                raise WorkspaceInvariantError("Exit progress journal is missing")
            pending = (
                None
                if journal.quarantined
                else self._claimed_exit_locked(continuation, claimed)
            )
            if admitted:
                if prepared is None:
                    raise WorkspaceInvariantError("admitted Exit Save lacks preparation")
                completion = tab.session._complete_save_state(
                    prepared,
                    error=error,
                )
                if not isinstance(completion, _CompletedSaveState):
                    raise WorkspaceInvariantError(
                        "Exit Save failure lost its exact ProjectSession owner"
                    )
                self._clear_lifecycle_operation_locked(
                    operation_id=prepared.operation_id,
                    tab_id=tab.tab_id,
                )
                journal.current_save_operation_id = None
                journal.current_save_tab_id = None
                journal.planned_save_tab_ids.discard(tab.tab_id)
            fresh = tab.session._observe_exit()
            if admitted or self._exit_tab_projection_changed(frozen, fresh):
                tab.tab_revision += 1
            if journal.quarantined:
                self._revision += 1
                cancelled_result = None
                replacement_state = None
                replacement = None
            elif pending is not None and (
                pending.claim_state is _PendingExitClaimState.CLAIMED
            ):
                cancelled_result = self._commit_exit_return_locked(
                    claimed.decision.operation_id
                )
                replacement_state = None
                replacement = None
            else:
                if pending is None:
                    raise WorkspaceInvariantError("Exit continuation is missing")
                pending.claim_state = _PendingExitClaimState.CONSUMED
                journal.discard_tab_ids.clear()
                journal.planned_save_tab_ids.clear()
                replacement = self._install_exit_replacement_locked(
                    operation_id=claimed.decision.operation_id,
                )
                self._revision += 1
                if replacement is None:
                    raise WorkspaceInvariantError(
                        "failed Exit Save cannot produce an empty replacement"
                    )
                replacement_state = self._observe_locked()
                cancelled_result = None
        if completion is not None:
            inner = tab.session._resolve_save_completion(completion)
        if journal.quarantined:
            raise WorkspaceInvariantError(
                "Exit-owned Save failed after Workspace quarantine"
            )
        if cancelled_result is not None:
            return cancelled_result
        if replacement is None or replacement_state is None:
            raise WorkspaceInvariantError("Exit Save failure resolution is missing")
        decision, next_continuation = replacement
        return WorkspaceLifecycleResult(
            WorkspaceLifecycleResultStatus.PENDING,
            claimed.decision.operation_id,
            replacement_state,
            pending_kind=WorkspaceLifecyclePendingKind.DECISION_REQUIRED,
            project_session_result=inner,
            decision=decision,
            continuation=next_continuation,
            error=error,
        )

    def _claimed_exit_locked(
        self,
        continuation: WorkspaceLifecycleContinuation,
        claimed: _ClaimedExitPlan,
    ) -> _PendingExit:
        if continuation != claimed.plan_continuation:
            raise WorkspaceInvariantError("claimed Exit plan continuation changed")
        pending = self._pending_exit.get(
            claimed.execution_continuation.continuation_id
        )
        if (
            pending is None
            or pending.continuation != claimed.execution_continuation
            or pending.claimed != claimed
            or pending.claim_state
            not in {
                _PendingExitClaimState.AVAILABLE,
                _PendingExitClaimState.CLAIMED,
            }
            or self._status is not WorkspaceStatus.EXIT_PREPARING
        ):
            raise WorkspaceInvariantError("claimed Exit plan lost its owner correlation")
        return pending

    @staticmethod
    def _exit_tab_projection_changed(
        frozen: ExitTabObservation,
        fresh: _ProjectSessionExitObservation,
    ) -> bool:
        return (
            frozen.is_dirty != fresh.is_dirty
            or frozen.path != fresh.path
            or frozen.has_attention != fresh.has_attention
        )

    def _install_exit_replacement_locked(
        self,
        *,
        operation_id: EntityId,
    ) -> tuple[ExitAggregateDecision, WorkspaceLifecycleContinuation] | None:
        journal = self._exit_journal
        if journal is None or journal.operation_id != operation_id:
            raise WorkspaceInvariantError("Exit progress journal is missing")
        if journal.quarantined:
            raise WorkspaceInvariantError("quarantined Exit cannot publish replacement")
        observations, frozen = self._observe_exit_tabs_locked()
        if not observations or not any(
            tab.is_dirty
            or tab.lifecycle_dependency is not None
            or tab.tasks
            for tab in observations
        ):
            return None
        decision = ExitAggregateDecision(
            decision_id=self._identity_factory("decision"),
            operation_id=operation_id,
            workspace_id=self._workspace_id,
            tabs=observations,
        )
        continuation = WorkspaceLifecycleContinuation(
            continuation_id=self._identity_factory("continuation"),
            kind=WorkspaceLifecycleContinuationKind.EXIT_APPLICATION,
            operation_id=operation_id,
            decision_id=decision.decision_id,
            workspace_id=self._workspace_id,
        )
        self._pending_exit[continuation.continuation_id] = _PendingExit(
            decision,
            continuation,
            frozen,
        )
        journal.result_status = WorkspaceLifecycleResultStatus.PENDING
        journal.pending_kind = WorkspaceLifecyclePendingKind.DECISION_REQUIRED
        journal.operation_phase = WorkspaceOperationPhase.WAITING_FOR_DECISION
        journal.decision = decision
        journal.continuation = continuation
        journal.continuation_claimed = False
        journal.current_save_operation_id = None
        journal.current_save_tab_id = None
        return decision, continuation

    def _advance_waiting_exit_dependency_locked(
        self,
        *,
        tab_id: EntityId,
        owner_operation_id: EntityId,
    ) -> EntityId | None:
        if self._status is not WorkspaceStatus.EXIT_PREPARING:
            return None
        journal = self._exit_journal
        if journal is None or journal.quarantined:
            return None
        pending = next(
            (
                candidate
                for candidate in self._pending_exit.values()
                if candidate.return_only
                and candidate.claim_state
                in {
                    _PendingExitClaimState.AVAILABLE,
                    _PendingExitClaimState.CLAIMED,
                }
                and any(
                    tab.tab_id == tab_id
                    and tab.lifecycle_dependency is not None
                    and tab.lifecycle_dependency.owner_operation_id
                    == owner_operation_id
                    for tab in candidate.decision.tabs
                )
            ),
            None,
        )
        if pending is None:
            return None
        if journal is None or journal.operation_id != pending.decision.operation_id:
            raise WorkspaceInvariantError("waiting Exit lost its progress journal")
        if journal.current_save_operation_id is not None:
            journal.deferred_dependency_operation_ids.add(owner_operation_id)
            return None
        pending.claim_state = _PendingExitClaimState.CONSUMED
        observations, _ = self._observe_exit_tabs_locked()
        unresolved = any(
            tab.lifecycle_dependency is not None
            or bool(tab.tasks)
            or (
                tab.is_dirty
                and tab.tab_id not in journal.discard_tab_ids
                and tab.tab_id not in journal.completed_save_tab_ids
            )
            for tab in observations
        )
        if unresolved:
            journal.discard_tab_ids.clear()
            replacement = self._install_exit_replacement_locked(
                operation_id=pending.decision.operation_id,
            )
            if replacement is None:
                raise WorkspaceInvariantError(
                    "unresolved Exit dependency produced no replacement"
                )
            return None
        self._status = WorkspaceStatus.EXITING
        journal.result_status = WorkspaceLifecycleResultStatus.PENDING
        journal.pending_kind = WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        journal.operation_phase = WorkspaceOperationPhase.TEARING_DOWN
        journal.decision = None
        journal.continuation = None
        journal.continuation_claimed = False
        return pending.decision.operation_id

    def _advance_waiting_exit_task_locked(
        self,
        *,
        tab: _Tab,
    ) -> EntityId | None:
        if self._status is not WorkspaceStatus.EXIT_PREPARING:
            return None
        journal = self._exit_journal
        if journal is None or journal.quarantined:
            return None
        pending = next(
            (
                candidate
                for candidate in self._pending_exit.values()
                if candidate.return_only
                and candidate.claim_state
                in {
                    _PendingExitClaimState.AVAILABLE,
                    _PendingExitClaimState.CLAIMED,
                }
                and any(
                    observed.tab_id == tab.tab_id and bool(observed.tasks)
                    for observed in candidate.decision.tabs
                )
            ),
            None,
        )
        if pending is None:
            return None
        if journal.current_save_operation_id is not None:
            return None
        pending.claim_state = _PendingExitClaimState.CONSUMED
        observations, _ = self._observe_exit_tabs_locked()
        unresolved = any(
            observed.lifecycle_dependency is not None
            or bool(observed.tasks)
            or (
                observed.is_dirty
                and observed.tab_id not in journal.discard_tab_ids
                and observed.tab_id not in journal.completed_save_tab_ids
            )
            for observed in observations
        )
        if unresolved:
            journal.discard_tab_ids.clear()
            replacement = self._install_exit_replacement_locked(
                operation_id=pending.decision.operation_id,
            )
            if replacement is None:
                raise WorkspaceInvariantError(
                    "Unresolved Exit task produced no replacement"
                )
            self._revision += 1
            return None
        self._status = WorkspaceStatus.EXITING
        journal.result_status = WorkspaceLifecycleResultStatus.PENDING
        journal.pending_kind = WorkspaceLifecyclePendingKind.CHILD_TERMINAL
        journal.operation_phase = WorkspaceOperationPhase.TEARING_DOWN
        journal.decision = None
        journal.continuation = None
        journal.continuation_claimed = False
        self._revision += 1
        return pending.decision.operation_id

    def _wait_for_exit_dependencies(
        self,
        continuation: WorkspaceLifecycleContinuation,
        claimed: _ClaimedExitPlan,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            resolved = self._claimed_plan_external_resolution_locked(claimed)
            if resolved is not None:
                return resolved
            pending = self._claimed_exit_locked(continuation, claimed)
            return_continuation = claimed.execution_continuation
            journal = self._exit_journal
            if journal is None or journal.operation_id != claimed.decision.operation_id:
                raise WorkspaceInvariantError("Exit progress journal is missing")
            journal.pending_kind = WorkspaceLifecyclePendingKind.CHILD_TERMINAL
            journal.operation_phase = WorkspaceOperationPhase.WAITING_FOR_TASK
            journal.decision = None
            journal.continuation = return_continuation
            journal.continuation_claimed = False
            self._revision += 1
            return WorkspaceLifecycleResult(
                WorkspaceLifecycleResultStatus.PENDING,
                claimed.decision.operation_id,
                self._observe_locked(),
                pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
                continuation=return_continuation,
            )

    def _accept_and_complete_exit(
        self,
        continuation: WorkspaceLifecycleContinuation,
        claimed: _ClaimedExitPlan,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            resolved = self._claimed_plan_external_resolution_locked(claimed)
            if resolved is not None:
                return resolved
            pending = self._claimed_exit_locked(continuation, claimed)
            if pending.claim_state is not _PendingExitClaimState.AVAILABLE:
                raise WorkspaceInvariantError(
                    "Exit acceptance cannot consume a claimed Return token"
                )
            observations, _ = self._observe_exit_tabs_locked()
            journal = self._exit_journal
            if journal is None or journal.operation_id != claimed.decision.operation_id:
                raise WorkspaceInvariantError("Exit progress journal is missing")
            task_actions = {
                (item.tab_id, item.runtime_id, item.task_observation_id): item.action
                for item in claimed.plan.task_items
            }
            if any(tab.lifecycle_dependency is not None for tab in observations):
                raise WorkspaceInvariantError("Exit cannot accept lifecycle dependencies")
            cancel_ports: list[tuple[_ActiveTaskPort, EntityId]] = []
            for observed_tab in observations:
                owner_tab = next(
                    item for item in self._tabs if item.tab_id == observed_tab.tab_id
                )
                for task in observed_tab.tasks:
                    action = task_actions.get(
                        (
                            observed_tab.tab_id,
                            observed_tab.runtime_id,
                            task.task_observation_id,
                        )
                    )
                    if action is not ExitTaskAction.CANCEL:
                        raise WorkspaceInvariantError(
                            "Exit cannot accept an unresolved Wait task"
                        )
                    if owner_tab.active_task is None:
                        raise WorkspaceInvariantError(
                            "Exit task lost its exact owner port"
                        )
                    owner_tab.runtime_generation += 1
                    owner_tab.runtime_revision += 1
                    owner_tab.tab_revision += 1
                    cancel_ports.append(
                        (owner_tab.active_task, task.task_observation_id)
                    )
            unauthorized = tuple(
                tab.tab_id
                for tab in observations
                if tab.is_dirty and tab.tab_id not in journal.discard_tab_ids
            )
            if unauthorized:
                raise WorkspaceInvariantError("Exit has unauthorized dirty tabs")
            pending.claim_state = _PendingExitClaimState.CONSUMED
            self._status = WorkspaceStatus.EXITING
            journal.result_status = WorkspaceLifecycleResultStatus.PENDING
            journal.pending_kind = WorkspaceLifecyclePendingKind.CHILD_TERMINAL
            journal.operation_phase = WorkspaceOperationPhase.TEARING_DOWN
            journal.decision = None
            journal.continuation = None
            journal.continuation_claimed = False
            self._revision += 1
            accepted = WorkspaceLifecycleResult(
                WorkspaceLifecycleResultStatus.PENDING,
                claimed.decision.operation_id,
                self._observe_locked(),
                pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
            )
        for port, task_observation_id in cancel_ports:
            port.request_exit_task_action(
                task_observation_id,
                ExitTaskAction.CANCEL,
            )
        self._complete_exit(claimed.decision.operation_id)
        return accepted

    def _complete_exit(self, operation_id: EntityId) -> WorkspaceLifecycleResult:
        with self._lock:
            journal = self._exit_journal
            if (
                self._status is not WorkspaceStatus.EXITING
                or journal is None
                or journal.operation_id != operation_id
            ):
                return self._rejected(
                    operation_id,
                    self._exit_plan_stale_error(
                        operation_id,
                        reason="exit_not_accepted",
                    ),
                )
            tabs = tuple(self._tabs)
            ready_tabs = tuple(
                tab
                for tab in tabs
                if tab.exit_terminal_observation is None
                and self._active_task_locked(tab) is None
            )
        for tab in ready_tabs:
            with self._lock:
                journal = self._exit_journal
                if journal is None or journal.operation_id != operation_id:
                    raise WorkspaceInvariantError("Exit progress journal is missing")
                progress = journal.child_teardown.get(tab.tab_id)
            if progress is None:
                prepared = self._prepare_exit_child(
                    operation_id=operation_id,
                    tab=tab,
                )
                progress = _ExitChildTeardownProgress(tab, prepared)
                with self._lock:
                    journal = self._exit_journal
                    if (
                        journal is None
                        or journal.operation_id != operation_id
                        or tab not in self._tabs
                    ):
                        raise WorkspaceInvariantError(
                            "Exit child progress lost its aggregate owner"
                        )
                    existing = journal.child_teardown.setdefault(
                        tab.tab_id,
                        progress,
                    )
                    if existing is not progress:
                        raise WorkspaceInvariantError(
                            "Exit child acquired duplicate teardown progress"
                        )
            if not progress.accepted:
                self._accept_exit_child(
                    operation_id=operation_id,
                    tab=tab,
                    prepared=progress.prepared,
                )
                with self._lock:
                    progress.accepted = True
            try:
                self._terminal_exit_child(
                    operation_id=operation_id,
                    progress=progress,
                )
            except BaseException as error:
                self._record_teardown_failure(
                    operation_id=operation_id,
                    tab=tab,
                    error=error,
                )
                raise
        with self._lock:
            journal = self._exit_journal
            if (
                self._status is not WorkspaceStatus.EXITING
                or journal is None
                or journal.operation_id != operation_id
                or tuple(self._tabs) != tabs
            ):
                raise WorkspaceInvariantError(
                    "Exit children lost their aggregate terminal correlation"
                )
            if any(tab.exit_terminal_observation is None for tab in tabs):
                return WorkspaceLifecycleResult(
                    WorkspaceLifecycleResultStatus.PENDING,
                    operation_id,
                    self._observe_locked(),
                    pending_kind=WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
                )
            for tab in tabs:
                tab.tab_revision += 1
            self._tabs.clear()
            self._current_tab_id = None
            self._lifecycle_operations.clear()
            self._pending_exit.clear()
            self._status = WorkspaceStatus.CLOSED
            journal.result_status = WorkspaceLifecycleResultStatus.COMMITTED
            journal.pending_kind = None
            journal.operation_phase = None
            journal.decision = None
            journal.continuation = None
            journal.continuation_claimed = False
            journal.current_save_operation_id = None
            journal.current_save_tab_id = None
            journal.child_teardown.clear()
            if (
                self._operation_error is not None
                and self._operation_error.operation_id == operation_id
            ):
                self._operation_error = None
            self._revision += 1
            return WorkspaceLifecycleResult(
                WorkspaceLifecycleResultStatus.COMMITTED,
                operation_id,
                self._observe_locked(),
            )

    def _prepare_exit_child(
        self,
        *,
        operation_id: EntityId,
        tab: _Tab,
    ) -> _PreparedClose:
        with self._lock:
            journal = self._exit_journal
            if (
                self._status is not WorkspaceStatus.EXITING
                or journal is None
                or journal.operation_id != operation_id
                or tab not in self._tabs
                or tab.exit_terminal_observation is not None
            ):
                raise WorkspaceInvariantError(
                    "Exit child preparation lost its aggregate owner"
                )
            observation = tab.session._observe_exit()
            if (
                observation.status is not ProjectSessionStatus.READY
                or (
                    observation.is_dirty
                    and tab.tab_id not in journal.discard_tab_ids
                )
            ):
                raise WorkspaceInvariantError(
                    "Exit terminal Close precondition is inconsistent"
                )
            child_operation_id = self._identity_factory("exit-close")
            self._register_lifecycle_operation_locked(
                operation_id=child_operation_id,
                operation_kind=WorkspaceOperationKind.CLOSE_TAB,
                tab=tab,
            )
            preparation = tab.session._prepare_close_state(
                operation_id=child_operation_id
            )
            if not isinstance(preparation, _PreparedClose):
                rejected_preparation = preparation
                prepared = None
            else:
                rejected_preparation = None
                prepared = preparation
                tab.tab_revision += 1
                self._revision += 1
        if rejected_preparation is not None:
            rejected = tab.session._resolve_close_preparation(rejected_preparation)
            self._quarantine(operation_id, rejected)
        if prepared is None:
            raise WorkspaceInvariantError("Exit child preparation produced no owner")
        return prepared

    def _accept_exit_child(
        self,
        *,
        operation_id: EntityId,
        tab: _Tab,
        prepared: _PreparedClose,
    ) -> None:
        with self._lock:
            journal = self._exit_journal
            observation = tab.session._observe_exit()
            if (
                self._status is not WorkspaceStatus.EXITING
                or journal is None
                or journal.operation_id != operation_id
                or tab not in self._tabs
                or tab.exit_terminal_observation is not None
                or observation.status
                is not ProjectSessionStatus.CLOSE_PREPARING
                or observation.operation_id != prepared.operation_id
                or prepared.session_id != tab.session.session_id
            ):
                raise WorkspaceInvariantError(
                    "Exit child acceptance lost its exact owner"
                )
            accepted = tab.session._begin_close_state(prepared)
            accepted_state = (
                accepted.state
                if isinstance(accepted, _CompletedCloseState)
                else None
            )
            if (
                not isinstance(accepted, _CompletedCloseState)
                or accepted.status is not ProjectSessionOperationStatus.COMMITTED
                or accepted.operation_id != prepared.operation_id
                or accepted_state is None
                or accepted_state.status is not ProjectSessionStatus.CLOSING
            ):
                self._quarantine(operation_id, accepted)
            tab.tab_revision += 1
            self._revision += 1
        tab.session._resolve_close_completion(accepted)

    def _terminal_exit_child(
        self,
        *,
        operation_id: EntityId,
        progress: _ExitChildTeardownProgress,
    ) -> None:
        tab = progress.tab
        prepared = progress.prepared
        if not progress.preview_completed:
            preview_teardown = tab.preview_teardown
            if preview_teardown is not None:
                preview_teardown.teardown_preview()
            with self._lock:
                journal = self._exit_journal
                if (
                    journal is None
                    or journal.operation_id != operation_id
                    or journal.child_teardown.get(tab.tab_id) is not progress
                ):
                    raise WorkspaceInvariantError(
                        "Exit child teardown lost its exact progress"
                    )
                progress.preview_completed = True
        with self._lock:
            journal = self._exit_journal
            observation = tab.session._observe_exit()
            if (
                self._status is not WorkspaceStatus.EXITING
                or journal is None
                or journal.operation_id != operation_id
                or tab not in self._tabs
                or tab.exit_terminal_observation is not None
                or observation.status is not ProjectSessionStatus.CLOSING
                or observation.operation_id != prepared.operation_id
            ):
                raise WorkspaceInvariantError(
                    "Exit child terminal lost its exact owner"
                )
            terminal = tab.session._commit_close_state(
                operation_id=prepared.operation_id
            )
            terminal_observation = (
                terminal.terminal_observation
                if isinstance(terminal, _CompletedCloseState)
                else None
            )
            if (
                not isinstance(terminal, _CompletedCloseState)
                or terminal.status is not ProjectSessionOperationStatus.COMMITTED
                or terminal.operation_id != prepared.operation_id
                or terminal_observation is None
                or terminal_observation.state.status
                is not ProjectSessionStatus.CLOSED
                or terminal_observation.state.session_id != prepared.session_id
                or terminal_observation.state.session_revision
                != observation.session_revision + 1
            ):
                self._quarantine(operation_id, terminal)
            tab.exit_terminal_observation = replace(
                observation,
                status=ProjectSessionStatus.CLOSING,
                session_revision=terminal_observation.state.session_revision,
            )
            self._clear_lifecycle_operation_locked(
                operation_id=prepared.operation_id,
                tab_id=tab.tab_id,
            )
            self._revision += 1
        tab.session._resolve_close_completion(terminal)

    def _retry_exit_teardown(
        self,
        *,
        operation_id: EntityId,
    ) -> WorkspaceLifecycleResult:
        with self._lock:
            journal = self._exit_journal
            if (
                self._status is not WorkspaceStatus.EXITING
                or journal is None
                or journal.operation_id != operation_id
                or journal.quarantined
            ):
                error = self._exit_plan_stale_error(
                    operation_id,
                    reason="teardown_owner_mismatch",
                )
            else:
                error = None
        if error is not None:
            return self._rejected(operation_id, error)
        return self._complete_exit(operation_id)

    def _publish(
        self,
        *,
        operation_id: EntityId,
        project: Project,
        snapshot: ProjectSemanticSnapshot,
        target: Path,
        replace_existing: bool,
    ):
        plan = self._storage.prepare_publication(
            _PrepareProjectPublicationRequest(
                operation_id,
                project,
                snapshot,
                target,
                replace_existing,
            )
        )
        outcome = self._storage.publish_prepared(plan)
        if outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
            self._storage.discard_prepared(plan)
        return outcome

    def _publication_failure(self, operation_id, reservation_id, outcome):
        if outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN:
            self._quarantine(operation_id, outcome)
        with self._lock:
            self._reservations.pop(reservation_id, None)
        return self._rejected(operation_id, outcome.error)

    def _quarantine(self, operation_id: EntityId, evidence: object) -> None:
        with self._lock:
            self._quarantined[operation_id] = evidence
            if self._exit_journal is not None and self._status in {
                WorkspaceStatus.EXIT_PREPARING,
                WorkspaceStatus.EXITING,
            }:
                self._exit_journal.quarantined = True
                for pending in self._pending_exit.values():
                    pending.claim_state = _PendingExitClaimState.CONSUMED
            self._revision += 1
        raise WorkspaceInvariantError(
            f"Project publication outcome is unknown for operation {operation_id}"
        )

    def _commit_new_or_open(
        self,
        *,
        operation_id: EntityId,
        reservation_id: EntityId,
        staged: _StagedProjectSession,
        tab_id: EntityId,
        runtime_id: EntityId,
        identity: _ProjectPathIdentity | None,
    ) -> WorkspaceLifecycleResult:
        if identity is None:
            self._quarantine(operation_id, staged)
        with self._lock:
            published = staged._consume_for_workspace_commit(operation_id=operation_id)
            tab = _Tab(tab_id, published.session, runtime_id, 0, 0, 0, identity)
            self._tabs.append(tab)
            self._current_tab_id = tab_id
            self._reservations.pop(reservation_id, None)
            self._revision += 1
        return self._result(WorkspaceLifecycleResultStatus.COMMITTED, operation_id)

    def _exact_tab(self, request) -> tuple[_Tab, _ProjectSessionExitObservation]:
        tab = self._tab(request.tab_id)
        if tab.session.session_id != request.session_id:
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_STALE,
                "ProjectSession identity is stale",
                WorkspaceOperationPhase.PREPARING,
                tab_id=request.tab_id,
                session_id=request.session_id,
            )
        observation = self._tab_exit_observation_locked(tab)
        if (
            tab.tab_revision != request.expected_tab_revision
            or observation.session_revision != request.expected_session_revision
            or observation.project_revision != getattr(
                request, "expected_project_revision", observation.project_revision
            )
        ):
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_STALE,
                "Project tab observation is stale",
                WorkspaceOperationPhase.PREPARING,
                tab_id=request.tab_id,
                session_id=request.session_id,
            )
        return tab, observation

    def _exact_save_tab_locked(
        self,
        request: SaveWorkspaceProjectRequest | SaveWorkspaceProjectAsRequest,
    ) -> tuple[_Tab, _ProjectSessionExitObservation]:
        tab = self._tab(request.tab_id)
        if tab.session.session_id != request.session_id:
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_STALE,
                "ProjectSession identity is stale",
                WorkspaceOperationPhase.PREPARING,
                tab_id=request.tab_id,
                session_id=request.session_id,
            )
        observation = tab.session._observe_exit()
        if (
            tab.tab_revision != request.expected_tab_revision
            or observation.session_revision != request.expected_session_revision
            or observation.project_revision != request.expected_project_revision
        ):
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_STALE,
                "Project tab observation is stale",
                WorkspaceOperationPhase.PREPARING,
                tab_id=request.tab_id,
                session_id=request.session_id,
            )
        return tab, observation

    def _admit_workspace(self, expected_revision: int) -> None:
        if self._status is not WorkspaceStatus.ACTIVE:
            raise self._operation_error_value(
                (
                    WorkspaceOperationErrorCode.EXIT_IN_PROGRESS
                    if self._status in {
                        WorkspaceStatus.EXIT_PREPARING,
                        WorkspaceStatus.EXITING,
                    }
                    else WorkspaceOperationErrorCode.NOT_ACTIVE
                ),
                (
                    "Workspace Exit is in progress"
                    if self._status in {
                        WorkspaceStatus.EXIT_PREPARING,
                        WorkspaceStatus.EXITING,
                    }
                    else "Workspace is not active"
                ),
                WorkspaceOperationPhase.PREPARING,
            )
        if expected_revision != self._revision:
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_STALE,
                "Workspace observation is stale",
                WorkspaceOperationPhase.PREPARING,
            )

    def _admit_persistent_mutation_locked(
        self,
        *,
        operation_id: EntityId | None,
    ) -> None:
        if self._status is WorkspaceStatus.ACTIVE:
            return
        raise self._operation_error_value(
            (
                WorkspaceOperationErrorCode.EXIT_IN_PROGRESS
                if self._status in {
                    WorkspaceStatus.EXIT_PREPARING,
                    WorkspaceStatus.EXITING,
                }
                else WorkspaceOperationErrorCode.NOT_ACTIVE
            ),
            (
                "Workspace Exit is in progress"
                if self._status in {
                    WorkspaceStatus.EXIT_PREPARING,
                    WorkspaceStatus.EXITING,
                }
                else "Workspace is not active"
            ),
            WorkspaceOperationPhase.PREPARING,
            operation_id=operation_id,
        )

    def _admit_current_switch_locked(self, expected_revision: int) -> None:
        if self._status not in {
            WorkspaceStatus.ACTIVE,
            WorkspaceStatus.EXIT_PREPARING,
        }:
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.NOT_ACTIVE,
                "Workspace does not accept current-tab switches",
                WorkspaceOperationPhase.PREPARING,
            )
        if expected_revision != self._revision:
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_STALE,
                "Workspace observation is stale",
                WorkspaceOperationPhase.PREPARING,
            )

    def _reserve(self, path: Path, *, operation_id: EntityId):
        return self._reserve_identity(
            self._inspect(path, _ProjectPathInspectionPurpose.PREPARE),
            operation_id=operation_id,
        )

    def _reserve_identity(self, identity, *, operation_id):
        owner = self._find_identity_owner(identity)
        if owner is not None:
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.PATH_OWNED_BY_OTHER_TAB,
                "Project path is already owned by another tab",
                WorkspaceOperationPhase.PREPARING,
                operation_id=operation_id,
                tab_id=owner.tab_id,
                path=identity.publication_path,
            )
        for reservation in self._reservations.values():
            if _identities_overlap(identity, reservation):
                raise self._operation_error_value(
                    WorkspaceOperationErrorCode.PATH_RESERVED,
                    "Project path is reserved by another operation",
                    WorkspaceOperationPhase.PREPARING,
                    operation_id=operation_id,
                    path=identity.publication_path,
                )
        reservation_id = operation_id
        self._reservations[reservation_id] = identity
        return identity, reservation_id

    def _inspect(self, path: Path, purpose):
        try:
            _validate_target(path)
            return self._identity_port.inspect(path, purpose)
        except WorkspaceOperationError:
            raise
        except (OSError, TypeError, ValueError) as error:
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.PATH_IDENTITY_UNAVAILABLE,
                "Project path identity could not be established",
                WorkspaceOperationPhase.PREPARING,
                path=path if isinstance(path, Path) else None,
                cause_code=type(error).__name__,
            ) from error

    def _revalidate_claim(self, tab: _Tab) -> None:
        fresh = self._inspect(
            tab.identity.publication_path,
            _ProjectPathInspectionPurpose.PREPUBLICATION,
        )
        if not _same_observed_object(tab.identity, fresh):
            raise self._operation_error_value(
                WorkspaceOperationErrorCode.PATH_IDENTITY_CHANGED,
                "The Project target changed since it was opened",
                WorkspaceOperationPhase.PREPARING,
                tab_id=tab.tab_id,
                path=tab.identity.publication_path,
            )

    def _find_identity_owner(self, identity):
        return next(
            (tab for tab in self._tabs if _identities_overlap(identity, tab.identity)),
            None,
        )

    def _release_operation_reservations(self, operation_id):
        self._reservations.pop(operation_id, None)

    def _tab(self, tab_id: EntityId) -> _Tab:
        for tab in self._tabs:
            if tab.tab_id == tab_id:
                return tab
        raise self._operation_error_value(
            WorkspaceOperationErrorCode.TAB_UNKNOWN,
            "Workspace tab is unknown",
            WorkspaceOperationPhase.PREPARING,
            tab_id=tab_id,
        )

    def _exit_delivery_locked(self) -> ExitLifecycleDelivery | None:
        journal = self._exit_journal
        if journal is None or journal.quarantined:
            return None
        return ExitLifecycleDelivery(
            workspace_id=self._workspace_id,
            operation_id=journal.operation_id,
            result_status=journal.result_status,
            pending_kind=journal.pending_kind,
            decision=journal.decision,
            continuation=journal.continuation,
            continuation_claimed=journal.continuation_claimed,
        )

    @staticmethod
    def _tab_exit_observation_locked(tab: _Tab) -> _ProjectSessionExitObservation:
        if tab.exit_terminal_observation is not None:
            return tab.exit_terminal_observation
        return tab.session._observe_exit()

    def _observe_locked(self) -> WorkspaceState:
        tabs = []
        for tab in self._tabs:
            state = self._tab_exit_observation_locked(tab)
            self._sync_tab_projection_revision_locked(tab, state)
            tabs.append(
                ProjectTabState(
                    tab.tab_id,
                    state.session_id,
                    tab.runtime_id,
                    tab.runtime_generation,
                    _tab_status(state.status),
                    tab.tab_revision,
                    state.session_revision,
                    state.project_revision,
                    tab.runtime_revision,
                    state.display_name,
                    state.path,
                    state.source_kind,
                    state.is_dirty,
                    tab.tab_id == self._current_tab_id,
                    state.operation_id,
                    state.has_attention,
                )
            )
        operations = tuple(
            WorkspaceOperationState(
                pending.operation_id,
                WorkspaceOperationKind.OPEN_PROJECT,
                WorkspaceOperationPhase.WAITING_FOR_DECISION,
                cancellable=True,
            )
            for pending in self._pending_legacy.values()
        ) + tuple(
            WorkspaceOperationState(
                pending.decision.operation_id,
                WorkspaceOperationKind.CLOSE_TAB,
                WorkspaceOperationPhase.WAITING_FOR_DECISION,
                target_tab_id=pending.decision.tab_id,
                cancellable=True,
            )
            for pending in self._pending_close.values()
        ) + tuple(
            WorkspaceOperationState(
                pending.decision.operation_id,
                WorkspaceOperationKind.CLOSE_TAB,
                (
                    WorkspaceOperationPhase.WAITING_FOR_DECISION
                    if pending.accepted is None
                    else WorkspaceOperationPhase.WAITING_FOR_TASK
                ),
                target_tab_id=pending.decision.tab_id,
                cancellable=pending.accepted is None,
            )
            for pending in self._pending_task_close.values()
        ) + tuple(
            WorkspaceOperationState(
                progress.operation_id,
                WorkspaceOperationKind.CLOSE_TAB,
                WorkspaceOperationPhase.TEARING_DOWN,
                target_tab_id=progress.tab.tab_id,
                cancellable=False,
            )
            for progress in self._close_teardown.values()
        )
        if (
            self._exit_journal is not None
            and not self._exit_journal.quarantined
            and self._status is not WorkspaceStatus.CLOSED
        ):
            operations += (
                WorkspaceOperationState(
                    self._exit_journal.operation_id,
                    WorkspaceOperationKind.EXIT_APPLICATION,
                    self._exit_journal.operation_phase,
                    cancellable=(
                        self._status is WorkspaceStatus.EXIT_PREPARING
                        and self._exit_journal.continuation is not None
                        and not self._exit_journal.continuation_claimed
                    ),
                ),
            )
        return WorkspaceState(
            self._workspace_id,
            self._status,
            self._revision,
            tuple(tabs),
            self._current_tab_id,
            operations,
            (
                ExportSlotState()
                if self._export_slot_lease is None
                else ExportSlotState(
                    ExportSlotStatus.OCCUPIED,
                    self._export_slot_lease.tab_id,
                    self._export_slot_lease.job_id,
                )
            ),
            self._operation_error,
            self._exit_delivery_locked(),
        )

    @staticmethod
    def _sync_tab_projection_revision_locked(
        tab: _Tab,
        state: _ProjectSessionExitObservation,
    ) -> None:
        project_delta = state.project_revision - tab.projected_project_revision
        if project_delta < 0:
            raise WorkspaceInvariantError(
                "Project tab projection revision moved backwards"
            )
        tab.tab_revision += project_delta
        tab.projected_project_revision = state.project_revision

    def _result(
        self,
        status,
        operation_id,
        *,
        project_session_result=None,
        error=None,
    ):
        return WorkspaceLifecycleResult(
            status,
            operation_id,
            self.observe(),
            project_session_result=project_session_result,
            error=error,
        )

    def _result_from_state(
        self,
        status: WorkspaceLifecycleResultStatus,
        operation_id: EntityId | None,
        workspace_state: WorkspaceState,
        *,
        project_session_result: ProjectSessionOperationResult | None = None,
        error: WorkspaceOperationError
        | ProjectSessionError
        | ProjectStorageError
        | None = None,
    ) -> WorkspaceLifecycleResult:
        return WorkspaceLifecycleResult(
            status,
            operation_id,
            workspace_state,
            project_session_result=project_session_result,
            error=error,
        )

    def _rejected(self, operation_id, error):
        return WorkspaceLifecycleResult(
            WorkspaceLifecycleResultStatus.REJECTED,
            operation_id,
            self.observe(),
            error=error,
        )

    def _stale(self, operation_id, subject):
        return self._rejected(
            operation_id,
            self._operation_error_value(
                WorkspaceOperationErrorCode.OPERATION_STALE,
                f"{subject} is stale",
                WorkspaceOperationPhase.PREPARING,
                operation_id=operation_id,
            ),
        )

    def _legacy_stale(self, operation_id, *, subject, reason):
        return self._rejected(
            operation_id,
            self._legacy_stale_error(
                operation_id,
                subject=subject,
                reason=reason,
            ),
        )

    def _legacy_stale_error(self, operation_id, *, subject, reason):
        return self._operation_error_value(
            WorkspaceOperationErrorCode.OPERATION_STALE,
            f"{subject} is stale",
            WorkspaceOperationPhase.PREPARING,
            operation_id=operation_id,
            details={"reason": reason},
        )

    def _operation_error_value(
        self,
        code,
        message,
        phase,
        *,
        operation_id=None,
        tab_id=None,
        session_id=None,
        runtime_id=None,
        path=None,
        cause_code=None,
        details=None,
    ):
        return WorkspaceOperationError(
            code,
            message,
            phase,
            self._workspace_id,
            operation_id,
            tab_id,
            session_id,
            runtime_id,
            path,
            cause_code,
            tuple(sorted((details or {}).items())),
        )


def _tab_status(status: ProjectSessionStatus) -> ProjectTabStatus:
    return {
        ProjectSessionStatus.READY: ProjectTabStatus.READY,
        ProjectSessionStatus.SAVING: ProjectTabStatus.SAVING,
        ProjectSessionStatus.CLOSE_PREPARING: ProjectTabStatus.CLOSE_PREPARING,
        ProjectSessionStatus.CLOSING: ProjectTabStatus.CLOSING,
    }.get(status, ProjectTabStatus.CLOSING)


def _validate_target(path: Path) -> None:
    if not isinstance(path, Path) or not path.is_absolute():
        raise ValueError("Project path must be an absolute Path")
    if path.suffix != ".movix":
        raise ValueError("Project path must use the canonical .movix suffix")


def _workspace_lifecycle_identity(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    if not value.strip():
        raise ValueError(f"{field_name} must be a non-empty identity")
    return value


def _trimmed_text(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    if not value or value != value.strip():
        raise ValueError(f"{field_name} must be a non-empty trimmed string")
    return value


def _absolute_path(value: object, field_name: str) -> Path:
    if not isinstance(value, Path):
        raise TypeError(f"{field_name} must be a Path")
    if not value.is_absolute():
        raise ValueError(f"{field_name} must be absolute")
    return value


def _exact_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field_name} must be bool")
    return value


def _semantic_sha256(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("semantic_sha256 must be a string")
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(
            "semantic_sha256 must be a 64-character lowercase hexadecimal digest"
        )
    return value


def _validate_exit_task_actions(
    kind: ExitTaskKind,
    phase: ExitTaskPhase,
    allowed: tuple[ExitTaskAction, ...],
) -> None:
    wait = (ExitTaskAction.WAIT,)
    wait_cancel = (ExitTaskAction.WAIT, ExitTaskAction.CANCEL)
    wait_abandon = (ExitTaskAction.WAIT, ExitTaskAction.ABANDON)
    valid: set[tuple[ExitTaskAction, ...]]
    if kind is ExitTaskKind.EXPORT:
        valid = {
            ExitTaskPhase.RUNNING: {wait, wait_cancel},
            ExitTaskPhase.CANCELLATION_REQUESTED: {wait},
            ExitTaskPhase.COMMITTING: {wait},
        }.get(phase, set())
    elif kind is ExitTaskKind.AI:
        valid = {
            ExitTaskPhase.QUEUED: {wait, wait_cancel},
            ExitTaskPhase.RUNNING: {wait, wait_cancel, wait_abandon},
            ExitTaskPhase.CANCELLATION_REQUESTED: {wait, wait_abandon},
            ExitTaskPhase.CANDIDATE_READY: {(ExitTaskAction.ABANDON,)},
            ExitTaskPhase.APPLYING: {wait},
        }.get(phase, set())
    else:
        valid = {
            ExitTaskPhase.QUEUED: {wait, wait_cancel, wait_abandon},
            ExitTaskPhase.RUNNING: {wait, wait_cancel, wait_abandon},
            ExitTaskPhase.CANCELLATION_REQUESTED: {wait, wait_abandon},
        }.get(phase, set())
    if allowed not in valid:
        raise ValueError("allowed is invalid for the task kind and phase")


def _validate_exit_plan_items(
    items: object,
    field_name: str,
    item_type: type,
    key: Callable[[object], object],
) -> None:
    if not isinstance(items, tuple):
        raise TypeError(f"{field_name} must be a tuple")
    if not all(isinstance(item, item_type) for item in items):
        raise TypeError(f"{field_name} contains an invalid item")
    keys = tuple(key(item) for item in items)
    if len(set(keys)) != len(keys):
        raise ValueError(f"{field_name} must not contain duplicate keys")


def _normalize_exit_plan(
    decision: ExitAggregateDecision,
    plan: ExitWorkspacePlan,
) -> tuple[ExitWorkspacePlan | None, str]:
    expected_tabs = tuple(
        tab
        for tab in decision.tabs
        if tab.lifecycle_dependency is None and tab.is_dirty
    )
    tab_items, duplicate = _index_exit_items(
        plan.tab_items,
        lambda item: (item.tab_id, item.session_id),
    )
    if duplicate:
        return None, "duplicate_tab_item"
    expected_tab_keys = {
        (tab.tab_id, tab.session_id) for tab in expected_tabs
    }
    if set(tab_items) != expected_tab_keys:
        return None, "tab_item_coverage"
    if any(
        tab_items[(tab.tab_id, tab.session_id)].decision not in tab.allowed
        for tab in expected_tabs
    ):
        return None, "tab_action_not_allowed"

    expected_lifecycle = tuple(
        (tab, tab.lifecycle_dependency)
        for tab in decision.tabs
        if tab.lifecycle_dependency is not None
    )
    lifecycle_items, duplicate = _index_exit_items(
        plan.lifecycle_items,
        lambda item: (
            item.tab_id,
            item.session_id,
            item.owner_operation_id,
        ),
    )
    if duplicate:
        return None, "duplicate_lifecycle_item"
    expected_lifecycle_keys = {
        (tab.tab_id, tab.session_id, dependency.owner_operation_id)
        for tab, dependency in expected_lifecycle
        if dependency is not None
    }
    if set(lifecycle_items) != expected_lifecycle_keys:
        return None, "lifecycle_item_coverage"
    if any(
        lifecycle_items[
            (tab.tab_id, tab.session_id, dependency.owner_operation_id)
        ].action
        not in dependency.allowed
        for tab, dependency in expected_lifecycle
        if dependency is not None
    ):
        return None, "lifecycle_action_not_allowed"

    expected_tasks = tuple(
        (tab, task)
        for tab in decision.tabs
        for task in tab.tasks
    )
    task_items, duplicate = _index_exit_items(
        plan.task_items,
        lambda item: (
            item.tab_id,
            item.runtime_id,
            item.task_observation_id,
        ),
    )
    if duplicate:
        return None, "duplicate_task_item"
    expected_task_keys = {
        (tab.tab_id, tab.runtime_id, task.task_observation_id)
        for tab, task in expected_tasks
    }
    if set(task_items) != expected_task_keys:
        return None, "task_item_coverage"
    if any(
        task_items[
            (tab.tab_id, tab.runtime_id, task.task_observation_id)
        ].action
        not in task.allowed
        for tab, task in expected_tasks
    ):
        return None, "task_action_not_allowed"

    normalized = ExitWorkspacePlan(
        workspace_id=plan.workspace_id,
        operation_id=plan.operation_id,
        decision_id=plan.decision_id,
        tab_items=tuple(
            tab_items[(tab.tab_id, tab.session_id)] for tab in expected_tabs
        ),
        lifecycle_items=tuple(
            lifecycle_items[
                (tab.tab_id, tab.session_id, dependency.owner_operation_id)
            ]
            for tab, dependency in expected_lifecycle
            if dependency is not None
        ),
        task_items=tuple(
            task_items[(tab.tab_id, tab.runtime_id, task.task_observation_id)]
            for tab, task in expected_tasks
        ),
    )
    return normalized, ""


def _index_exit_items(
    items: tuple,
    key: Callable[[object], object],
) -> tuple[dict[object, object], bool]:
    indexed: dict[object, object] = {}
    for item in items:
        item_key = key(item)
        if item_key in indexed:
            return {}, True
        indexed[item_key] = item
    return indexed, False


def _validate_close_decision_correlation(
    decision: CloseDirtyDecision | CloseTaskDecision,
) -> None:
    for field_name in (
        "decision_id",
        "operation_id",
        "tab_id",
        "session_id",
        "runtime_id",
    ):
        _workspace_lifecycle_identity(getattr(decision, field_name), field_name)
    for field_name in (
        "expected_tab_revision",
        "expected_session_revision",
        "expected_runtime_revision",
        "expected_runtime_generation",
    ):
        _revision(getattr(decision, field_name), field_name)


def _revision(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-bool non-negative integer")
    return value


@dataclass(frozen=True, slots=True)
class _ProjectJsonSource:
    source_bytes: bytes
    document: object


def _read_project_json_source(path: Path) -> _ProjectJsonSource:
    try:
        source_bytes = path.read_bytes()
        document = json.loads(source_bytes.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_JSON,
            "Project file is not valid UTF-8 JSON",
            details={"exception_type": type(error).__name__},
        ) from error
    return _ProjectJsonSource(source_bytes, document)


def _schema(document: object) -> str:
    if not isinstance(document, dict) or "schema" not in document:
        raise ProjectFormatError(
            ProjectFormatErrorCode.MISSING_FIELD,
            "Project JSON is missing schema",
            path="schema",
        )
    value = document["schema"]
    if not isinstance(value, str):
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Project JSON schema must be a string",
            path="schema",
        )
    return value


def _identities_overlap(left, right) -> bool:
    return left.location_key == right.location_key or (
        left.object_key is not None
        and right.object_key is not None
        and left.object_key == right.object_key
    )


def _same_observed_object(left, right) -> bool:
    return (
        left.location_key == right.location_key
        and left.volume_key == right.volume_key
        and left.exists == right.exists
        and left.is_regular_file == right.is_regular_file
        and left.object_key == right.object_key
    )


def _same_publication_identity(left, right) -> bool:
    return (
        left.requested_path == right.requested_path
        and left.publication_path == right.publication_path
        and left.location_key == right.location_key
        and left.object_key == right.object_key
        and left.volume_key == right.volume_key
        and left.exists == right.exists
        and left.is_regular_file == right.is_regular_file
    )


def _new_id(prefix: str) -> EntityId:
    return f"{prefix}-{uuid4().hex}"


__all__ = [
    "CloseDirtyDecision",
    "CloseProjectTabRequest",
    "CloseTaskAction",
    "CloseTaskDecision",
    "ContinueWorkspaceLifecycleRequest",
    "ExitAggregateDecision",
    "ExitLifecycleDelivery",
    "ExitLifecycleDependencyAction",
    "ExitLifecycleDependencyObservation",
    "ExitLifecycleDependencyPlanItem",
    "ExitTabObservation",
    "ExitTabPlanItem",
    "ExitTabDecision",
    "ExitTaskAction",
    "ExitTaskKind",
    "ExitTaskObservation",
    "ExitTaskPhase",
    "ExitTaskPlanItem",
    "ExitWorkspacePlan",
    "ExitWorkspaceRequest",
    "ExportSlotState",
    "ExportSlotStatus",
    "LegacyMigrationDecision",
    "LegacyTimelineObservation",
    "NewWorkspaceProjectRequest",
    "OpenRecentProjectRequest",
    "OpenWorkspaceProjectRequest",
    "ProjectTabState",
    "ProjectTabStatus",
    "ReorderProjectTabsRequest",
    "SaveWorkspaceProjectAsRequest",
    "SaveWorkspaceProjectRequest",
    "SwitchCurrentTabRequest",
    "Workspace",
    "WorkspaceLifecycleContinuation",
    "WorkspaceLifecycleContinuationKind",
    "WorkspaceLifecycleDecision",
    "WorkspaceLifecyclePendingKind",
    "WorkspaceLifecycleResult",
    "WorkspaceLifecycleResultStatus",
    "WorkspaceOperationError",
    "WorkspaceOperationErrorCode",
    "WorkspaceOperationKind",
    "WorkspaceOperationPhase",
    "WorkspaceOperationState",
    "WorkspaceState",
    "WorkspaceStatus",
]
