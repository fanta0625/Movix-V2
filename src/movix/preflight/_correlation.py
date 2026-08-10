"""Shared consumer correlation values and field-level comparison."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.program import (
    FullProgramQuery,
    ProgramEvaluationQuery,
    ProgramInputCorrelation,
    ProgramRangeRequest,
    ProgramTimeQuery,
)


class ConsumerKind(str, Enum):
    PREVIEW = "preview"
    EXPORT = "export"


class ConsumerPreflightStatus(str, Enum):
    READY = "ready"
    BLOCKED = "blocked"
    STALE = "stale"
    INVALID = "invalid"


class ConsumerPreflightCorrelationField(str, Enum):
    CONSUMER_KIND = "consumer_kind"
    REQUEST_ID = "request_id"
    REQUEST_REVISION = "request_revision"
    TAB_ID = "tab_id"
    SESSION_ID = "session_id"
    RUNTIME_ID = "runtime_id"
    RUNTIME_GENERATION = "runtime_generation"
    CONSUMER_GENERATION = "consumer_generation"
    PROGRAM_CORRELATION = "program_correlation"
    PROGRAM_QUERY = "program_query"
    SOURCE_CONTEXT_ID = "source_context_id"
    SOURCE_CONTEXT_REVISION = "source_context_revision"
    ACCEPTED_BASELINE_SET_ID = "accepted_baseline_set_id"
    ACCEPTED_BASELINE_REVISION = "accepted_baseline_revision"
    MEDIA_OBSERVATION_SET_ID = "media_observation_set_id"
    MEDIA_OBSERVATION_REVISION = "media_observation_revision"
    CAPABILITY_OBSERVATION_SET_ID = "capability_observation_set_id"
    CAPABILITY_OBSERVATION_REVISION = "capability_observation_revision"
    POLICY_ID = "policy_id"
    POLICY_REVISION = "policy_revision"


class CorrelationComponentOwnerKind(str, Enum):
    PROGRAM = "program"
    SOURCE_CONTEXT = "source_context"
    ACCEPTED_BASELINE = "accepted_baseline"
    MEDIA_OBSERVATION = "media_observation"
    CAPABILITY_OBSERVATION = "capability_observation"
    POLICY = "policy"


class RevisionRelation(str, Enum):
    OLDER = "older"
    AHEAD = "ahead"


def _require_id(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    if not value:
        raise ValueError(f"{field_name} must be non-empty")
    return value


def _require_revision(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be a non-bool integer")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return value


def is_program_query(value: object) -> bool:
    return isinstance(value, (FullProgramQuery, ProgramTimeQuery, ProgramRangeRequest))


@dataclass(frozen=True, slots=True)
class ConsumerPreflightCorrelation:
    consumer_kind: ConsumerKind
    request_id: str
    request_revision: int
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    consumer_generation: int
    program_correlation: ProgramInputCorrelation
    program_query: ProgramEvaluationQuery
    source_context_id: str
    source_context_revision: int
    accepted_baseline_set_id: str
    accepted_baseline_revision: int
    media_observation_set_id: str
    media_observation_revision: int
    capability_observation_set_id: str
    capability_observation_revision: int
    policy_id: str
    policy_revision: int

    def __post_init__(self) -> None:
        if not isinstance(self.consumer_kind, ConsumerKind):
            raise TypeError("consumer_kind must be a ConsumerKind")
        for field_name in (
            "request_id",
            "tab_id",
            "session_id",
            "runtime_id",
            "source_context_id",
            "accepted_baseline_set_id",
            "media_observation_set_id",
            "capability_observation_set_id",
            "policy_id",
        ):
            _require_id(getattr(self, field_name), field_name)
        for field_name in (
            "request_revision",
            "runtime_generation",
            "consumer_generation",
            "source_context_revision",
            "accepted_baseline_revision",
            "media_observation_revision",
            "capability_observation_revision",
            "policy_revision",
        ):
            _require_revision(getattr(self, field_name), field_name)
        if not isinstance(self.program_correlation, ProgramInputCorrelation):
            raise TypeError("program_correlation must be a ProgramInputCorrelation")
        if not is_program_query(self.program_query):
            raise TypeError("program_query must be a ProgramEvaluationQuery")


_CORRELATION_FIELDS = tuple(ConsumerPreflightCorrelationField)


def changed_correlation_fields(
    actual: ConsumerPreflightCorrelation,
    expected: ConsumerPreflightCorrelation,
) -> tuple[ConsumerPreflightCorrelationField, ...]:
    if not isinstance(actual, ConsumerPreflightCorrelation):
        raise TypeError("actual must be a ConsumerPreflightCorrelation")
    if not isinstance(expected, ConsumerPreflightCorrelation):
        raise TypeError("expected must be a ConsumerPreflightCorrelation")
    return tuple(
        field
        for field in _CORRELATION_FIELDS
        if getattr(actual, field.value) != getattr(expected, field.value)
    )


def stale_code_for_field(
    field: ConsumerPreflightCorrelationField,
) -> str:
    if field in (
        ConsumerPreflightCorrelationField.REQUEST_ID,
        ConsumerPreflightCorrelationField.REQUEST_REVISION,
        ConsumerPreflightCorrelationField.CONSUMER_KIND,
    ):
        return "request_superseded"
    if field in (
        ConsumerPreflightCorrelationField.TAB_ID,
        ConsumerPreflightCorrelationField.SESSION_ID,
    ):
        return "origin_superseded"
    if field in (
        ConsumerPreflightCorrelationField.RUNTIME_ID,
        ConsumerPreflightCorrelationField.RUNTIME_GENERATION,
    ):
        return "runtime_generation_changed"
    if field is ConsumerPreflightCorrelationField.CONSUMER_GENERATION:
        return "consumer_generation_changed"
    if field in (
        ConsumerPreflightCorrelationField.PROGRAM_CORRELATION,
        ConsumerPreflightCorrelationField.PROGRAM_QUERY,
    ):
        return "program_correlation_changed"
    if field in (
        ConsumerPreflightCorrelationField.SOURCE_CONTEXT_ID,
        ConsumerPreflightCorrelationField.SOURCE_CONTEXT_REVISION,
    ):
        return "source_context_changed"
    if field in (
        ConsumerPreflightCorrelationField.ACCEPTED_BASELINE_SET_ID,
        ConsumerPreflightCorrelationField.ACCEPTED_BASELINE_REVISION,
    ):
        return "accepted_baseline_changed"
    if field in (
        ConsumerPreflightCorrelationField.MEDIA_OBSERVATION_SET_ID,
        ConsumerPreflightCorrelationField.MEDIA_OBSERVATION_REVISION,
    ):
        return "media_observation_changed"
    if field in (
        ConsumerPreflightCorrelationField.CAPABILITY_OBSERVATION_SET_ID,
        ConsumerPreflightCorrelationField.CAPABILITY_OBSERVATION_REVISION,
    ):
        return "capability_observation_changed"
    return "policy_changed"
