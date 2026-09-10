from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import TYPE_CHECKING

from movix.core import EntityId, JSONValue

from ._snapshots import FrozenJSONDict, freeze_json, thaw_json

if TYPE_CHECKING:
    from .project_session import ProjectEditObservation


def _require_entity_id(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string EntityId")
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
    return value


def _clone_json(value: object, *, path: str, active: set[int]) -> JSONValue:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError(f"{path} must contain only finite numbers")
        return value
    if isinstance(value, list):
        identity = id(value)
        if identity in active:
            raise ValueError(f"{path} must not contain recursive containers")
        active.add(identity)
        try:
            return [
                _clone_json(item, path=f"{path}[{index}]", active=active)
                for index, item in enumerate(value)
            ]
        finally:
            active.remove(identity)
    if isinstance(value, Mapping):
        identity = id(value)
        if identity in active:
            raise ValueError(f"{path} must not contain recursive containers")
        active.add(identity)
        try:
            result: dict[str, JSONValue] = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TypeError(f"{path} keys must be strings")
                result[key] = _clone_json(
                    item,
                    path=f"{path}.{key}",
                    active=active,
                )
            return result
        finally:
            active.remove(identity)
    raise TypeError(f"{path} must be JSON-compatible")


def _clone_details(value: Mapping[str, JSONValue] | None) -> dict[str, JSONValue]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError("details must be a mapping or None")
    cloned = _clone_json(value, path="details", active=set())
    if not isinstance(cloned, dict):
        raise AssertionError("details must clone to a JSON object")
    return cloned


def _freeze_details(value: Mapping[str, JSONValue] | None) -> FrozenJSONDict:
    frozen = freeze_json(_clone_details(value))
    if not isinstance(frozen, FrozenJSONDict):
        raise AssertionError("details must freeze to a JSON object")
    return frozen


class ProjectEditStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class ProjectEditingErrorCode(str, Enum):
    NOTHING_TO_UNDO = "nothing_to_undo"
    NOTHING_TO_REDO = "nothing_to_redo"
    SESSION_STALE = "session_stale"
    SESSION_NOT_EDITABLE = "session_not_editable"
    PROJECT_STALE = "project_stale"
    TARGET_STALE = "target_stale"
    MUTATION_CONFLICT = "mutation_conflict"
    HISTORY_CONFLICT = "history_conflict"
    INVALID_REQUEST = "invalid_request"
    TRANSACTION_FAILED = "transaction_failed"
    TRACK_LOCKED = "track_locked"


@dataclass(frozen=True, slots=True, init=False)
class ProjectEditingError:
    code: ProjectEditingErrorCode
    message: str
    _details: FrozenJSONDict
    cause_code: str | None
    cause_path: str | None

    def __init__(
        self,
        code: ProjectEditingErrorCode,
        message: str,
        *,
        details: Mapping[str, JSONValue] | None = None,
        cause_code: str | None = None,
        cause_path: str | None = None,
    ) -> None:
        if not isinstance(code, ProjectEditingErrorCode):
            raise TypeError("code must be a ProjectEditingErrorCode")
        if not isinstance(message, str):
            raise TypeError("message must be a string")
        if cause_code is not None and not isinstance(cause_code, str):
            raise TypeError("cause_code must be a string or None")
        if cause_path is not None and not isinstance(cause_path, str):
            raise TypeError("cause_path must be a string or None")
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "message", message)
        object.__setattr__(self, "_details", _freeze_details(details))
        object.__setattr__(self, "cause_code", cause_code)
        object.__setattr__(self, "cause_path", cause_path)

    @property
    def details(self) -> Mapping[str, JSONValue]:
        thawed = thaw_json(self._details)
        if not isinstance(thawed, dict):
            raise AssertionError("frozen details must thaw to a JSON object")
        return _clone_details(thawed)


@dataclass(frozen=True, slots=True)
class ProjectEditResult:
    status: ProjectEditStatus
    observation: ProjectEditObservation
    transaction_id: EntityId | None = None
    entry_id: EntityId | None = None
    error: ProjectEditingError | None = None

    def __post_init__(self) -> None:
        from .project_session import ProjectEditObservation

        if not isinstance(self.status, ProjectEditStatus):
            raise TypeError("status must be a ProjectEditStatus")
        if not isinstance(self.observation, ProjectEditObservation):
            raise TypeError("observation must be a ProjectEditObservation")
        if self.transaction_id is not None:
            object.__setattr__(
                self,
                "transaction_id",
                _require_entity_id(self.transaction_id, field_name="transaction_id"),
            )
        if self.entry_id is not None:
            object.__setattr__(
                self,
                "entry_id",
                _require_entity_id(self.entry_id, field_name="entry_id"),
            )
        if self.error is not None and not isinstance(self.error, ProjectEditingError):
            raise TypeError("error must be a ProjectEditingError or None")

        if self.status is ProjectEditStatus.COMMITTED:
            if (
                self.transaction_id is None
                or self.entry_id is None
                or self.error is not None
            ):
                raise ValueError(
                    "COMMITTED requires transaction_id, entry_id, and no error"
                )
        elif self.status is ProjectEditStatus.NO_OP:
            if (
                self.transaction_id is None
                or self.entry_id is not None
                or self.error is not None
            ):
                raise ValueError(
                    "NO_OP requires transaction_id and cannot carry entry or error"
                )
        elif self.status is ProjectEditStatus.CANCELLED:
            if self.entry_id is not None or self.error is not None:
                raise ValueError("CANCELLED cannot carry entry or error")
        elif self.status is ProjectEditStatus.REJECTED:
            if self.entry_id is not None or self.error is None:
                raise ValueError("REJECTED requires an error and no entry_id")
