from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import EntityId


def _require_entity_id(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string EntityId")
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
    return value


def _require_non_negative_int(value: object, *, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-bool non-negative integer")
    return value


class ProjectMutationOrigin(str, Enum):
    MANUAL = "manual"
    MEDIA = "media"
    ACCEPTED_AI = "accepted_ai"


@dataclass(frozen=True, slots=True)
class ProjectHistoryItemMetadata:
    entry_id: EntityId
    transaction_id: EntityId
    name: str
    impact_summary: tuple[str, ...]
    origin: ProjectMutationOrigin

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "entry_id",
            _require_entity_id(self.entry_id, field_name="entry_id"),
        )
        object.__setattr__(
            self,
            "transaction_id",
            _require_entity_id(self.transaction_id, field_name="transaction_id"),
        )
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not self.name.strip():
            raise ValueError("name must be non-empty after stripping whitespace")
        if not isinstance(self.impact_summary, tuple):
            raise TypeError("impact_summary must be a tuple")
        if any(not isinstance(item, str) for item in self.impact_summary):
            raise TypeError("impact_summary must contain strings")
        if not isinstance(self.origin, ProjectMutationOrigin):
            raise TypeError("origin must be a ProjectMutationOrigin")


@dataclass(frozen=True, slots=True)
class ProjectHistoryObservation:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    cursor: int
    entry_count: int
    can_undo: bool
    can_redo: bool
    next_undo: ProjectHistoryItemMetadata | None
    next_redo: ProjectHistoryItemMetadata | None
    #: Every committed entry in commit order, so a reader can show the whole
    #: history and where the cursor sits instead of only the next name. It is
    #: the same immutable metadata the next_* fields already carry and owns no
    #: Project content.
    entries: tuple[ProjectHistoryItemMetadata, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "session_id",
            _require_entity_id(self.session_id, field_name="session_id"),
        )
        object.__setattr__(
            self,
            "project_id",
            _require_entity_id(self.project_id, field_name="project_id"),
        )
        object.__setattr__(
            self,
            "sequence_id",
            _require_entity_id(self.sequence_id, field_name="sequence_id"),
        )
        cursor = _require_non_negative_int(self.cursor, field_name="cursor")
        entry_count = _require_non_negative_int(
            self.entry_count,
            field_name="entry_count",
        )
        if cursor > entry_count:
            raise ValueError("cursor must not exceed entry_count")
        if not isinstance(self.can_undo, bool) or not isinstance(self.can_redo, bool):
            raise TypeError("can_undo and can_redo must be bool values")
        if self.next_undo is not None and not isinstance(
            self.next_undo,
            ProjectHistoryItemMetadata,
        ):
            raise TypeError("next_undo must be ProjectHistoryItemMetadata or None")
        if self.next_redo is not None and not isinstance(
            self.next_redo,
            ProjectHistoryItemMetadata,
        ):
            raise TypeError("next_redo must be ProjectHistoryItemMetadata or None")
        if self.can_undo != (self.next_undo is not None):
            raise ValueError("can_undo must match next_undo availability")
        if self.can_redo != (self.next_redo is not None):
            raise ValueError("can_redo must match next_redo availability")
        if self.can_undo != (cursor > 0):
            raise ValueError("can_undo must match cursor")
        if self.can_redo != (cursor < entry_count):
            raise ValueError("can_redo must match cursor and entry_count")
        if not isinstance(self.entries, tuple) or any(
            not isinstance(entry, ProjectHistoryItemMetadata)
            for entry in self.entries
        ):
            raise TypeError(
                "entries must be a tuple of ProjectHistoryItemMetadata"
            )
        if self.entries and len(self.entries) != entry_count:
            raise ValueError("entries must match entry_count")
        object.__setattr__(self, "cursor", cursor)
        object.__setattr__(self, "entry_count", entry_count)
