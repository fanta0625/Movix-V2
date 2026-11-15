"""Session-only delivery queue, task states and recent terminal summaries.

Owner: ``movix.export``. One application-session :class:`DeliveryTaskOwner`
owns the visible waiting queue and every frozen delivery task. Execution stays
in the per-tab coordinator: the owner never decodes, encodes, publishes or
touches a Project, and it never persists a pending/running request.

Two deliberately different behaviours live here:

* the queue (queued/preflight/preparing/running/cancelling) exists only in the
  current application session and is never restored;
* a bounded recent terminal summary store keeps at most 20 summaries and at
  most 30 days (whichever comes first) and can be cleared by the user.

A retry, a re-export of the same frozen version to a new target, and a brand
new frozen request are always three distinct tasks with distinct identities.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field, replace
from enum import Enum
from fractions import Fraction
from pathlib import Path
from uuid import uuid4

from movix.core import LocalFileObservation

from .delivery import (
    DELIVERY_SUMMARY_VERSION,
    DeliveryFrozenRequest,
    DeliveryIssueCode,
    DeliveryTargetKind,
    DeliveryTargetLayout,
    DeliveryValidationError,
    _delivery_error,
    delivery_target_layout_for,
    refreeze_failed_targets,
    replace_delivery_targets,
)
from .report import ExportPublicationReport


DELIVERY_SUMMARY_LIMIT = 20
DELIVERY_SUMMARY_MAX_AGE_MS = 30 * 24 * 60 * 60 * 1000
DELIVERY_SUMMARY_DOCUMENT_UNREADABLE = "delivery_summary_document_unreadable"


class DeliveryTaskState(str, Enum):
    QUEUED = "queued"
    PREFLIGHT = "preflight"
    PREPARING = "preparing"
    RUNNING = "running"
    CANCELLING = "cancelling"
    SUCCEEDED = "succeeded"
    PARTIALLY_SUCCEEDED = "partially_succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"

    @property
    def is_active(self) -> bool:
        return self in _ACTIVE_STATES

    @property
    def is_terminal(self) -> bool:
        return self in _TERMINAL_STATES


_ACTIVE_STATES = frozenset(
    {
        DeliveryTaskState.PREFLIGHT,
        DeliveryTaskState.PREPARING,
        DeliveryTaskState.RUNNING,
        DeliveryTaskState.CANCELLING,
    }
)
_TERMINAL_STATES = frozenset(
    {
        DeliveryTaskState.SUCCEEDED,
        DeliveryTaskState.PARTIALLY_SUCCEEDED,
        DeliveryTaskState.FAILED,
        DeliveryTaskState.CANCELLED,
        DeliveryTaskState.STALE,
    }
)
_RETRYABLE_STATES = frozenset(
    {DeliveryTaskState.FAILED, DeliveryTaskState.CANCELLED}
)
_PHASE_TOKENS = frozenset(state.value for state in DeliveryTaskState)


def _reached_phase(
    phases: tuple[str, ...],
    state: DeliveryTaskState,
) -> tuple[str, ...]:
    """Append one reached phase; a repeated state is not a new phase."""

    value = state.value
    return phases if phases and phases[-1] == value else (*phases, value)


class DeliveryTargetState(str, Enum):
    PENDING = "pending"
    PUBLISHED = "published"
    FAILED = "failed"
    CANCELLED = "cancelled"
    NOT_ATTEMPTED = "not_attempted"


@dataclass(frozen=True, slots=True)
class DeliveryTargetResult:
    """One delivery file's independent publication and open-result state."""

    kind: DeliveryTargetKind
    path: str
    state: DeliveryTargetState = DeliveryTargetState.PENDING
    size_bytes: int | None = None
    error_code: str | None = None
    error_details: tuple[tuple[str, str], ...] = ()
    publication: ExportPublicationReport | None = None
    open_error_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, DeliveryTargetKind):
            raise TypeError("kind must be a DeliveryTargetKind")
        if not isinstance(self.path, str) or not self.path:
            raise ValueError("path must be a non-empty string")
        if not isinstance(self.state, DeliveryTargetState):
            raise TypeError("state must be a DeliveryTargetState")
        if self.size_bytes is not None and (
            isinstance(self.size_bytes, bool)
            or not isinstance(self.size_bytes, int)
            or self.size_bytes < 0
        ):
            raise ValueError("size_bytes must be a non-negative int or None")
        if self.publication is not None and not isinstance(
            self.publication,
            ExportPublicationReport,
        ):
            raise TypeError(
                "publication must be an ExportPublicationReport or None"
            )
        pairs = tuple(tuple(pair) for pair in self.error_details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in pairs
        ):
            raise TypeError("error_details must contain string pairs")
        object.__setattr__(self, "error_details", tuple(sorted(pairs)))

    @property
    def is_published(self) -> bool:
        return self.state is DeliveryTargetState.PUBLISHED


def _initial_targets(
    request: DeliveryFrozenRequest,
) -> tuple[DeliveryTargetResult, ...]:
    targets: list[DeliveryTargetResult] = []
    for kind in request.target_kinds:
        path = (
            request.video_target_path
            if kind is DeliveryTargetKind.VIDEO
            else request.sidecar_target_path
        )
        if path is None:
            raise ValueError(
                "a frozen target kind must carry its exact target path"
            )
        targets.append(DeliveryTargetResult(kind, path))
    return tuple(targets)


@dataclass(frozen=True, slots=True)
class DeliveryTask:
    """One delivery execution: one frozen request and its per-file results."""

    task_id: str
    request: DeliveryFrozenRequest
    state: DeliveryTaskState
    created_at_ms: int
    updated_at_ms: int
    targets: tuple[DeliveryTargetResult, ...]
    finished_at_ms: int | None = None
    progress: Fraction | None = None
    stage: str | None = None
    phases: tuple[str, ...] = ()
    error_code: str | None = None
    error_message: str | None = None
    error_phase: str | None = None
    stale_reason: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("task_id",):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty string")
        if not isinstance(self.request, DeliveryFrozenRequest):
            raise TypeError("request must be a DeliveryFrozenRequest")
        if not isinstance(self.state, DeliveryTaskState):
            raise TypeError("state must be a DeliveryTaskState")
        for field_name in ("created_at_ms", "updated_at_ms"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative int")
        targets = tuple(self.targets)
        if not targets or any(
            not isinstance(target, DeliveryTargetResult)
            for target in targets
        ):
            raise TypeError(
                "targets must contain DeliveryTargetResult values"
            )
        object.__setattr__(self, "targets", targets)
        if self.finished_at_ms is not None and (
            isinstance(self.finished_at_ms, bool)
            or not isinstance(self.finished_at_ms, int)
            or self.finished_at_ms < 0
        ):
            raise ValueError("finished_at_ms must be a non-negative int or None")
        if self.progress is not None and (
            not isinstance(self.progress, Fraction)
            or isinstance(self.progress, bool)
            or not 0 <= self.progress <= 1
        ):
            raise ValueError("progress must be a Fraction in [0, 1] or None")
        if self.state.is_terminal != (self.finished_at_ms is not None):
            raise ValueError(
                "a terminal task must carry its finish time and a non-terminal "
                "task must not"
            )
        phases = tuple(self.phases)
        if any(not isinstance(item, str) or not item for item in phases):
            raise ValueError("phases must contain non-empty state tokens")
        if any(item not in _PHASE_TOKENS for item in phases):
            raise ValueError("phases must contain known delivery states")
        if phases and phases[-1] != self.state.value:
            raise ValueError("the last reached phase must be the task state")
        object.__setattr__(self, "phases", phases)

    @property
    def published_targets(self) -> tuple[DeliveryTargetResult, ...]:
        return tuple(target for target in self.targets if target.is_published)

    @property
    def failed_targets(self) -> tuple[DeliveryTargetResult, ...]:
        return tuple(
            target
            for target in self.targets
            if target.state
            in (
                DeliveryTargetState.FAILED,
                DeliveryTargetState.CANCELLED,
                DeliveryTargetState.NOT_ATTEMPTED,
            )
        )

    @property
    def output_paths(self) -> tuple[str, ...]:
        return tuple(
            target.path for target in self.published_targets
        )

    @property
    def is_retryable(self) -> bool:
        return self.state in _RETRYABLE_STATES

    @property
    def recoverable_failed_kinds(self) -> tuple[DeliveryTargetKind, ...]:
        """Targets a partial delivery must recover with a new explicit request.

        Only failed, cancelled or not-attempted outputs qualify. Published
        outputs are never part of that request, so a later run cannot overwrite
        them.
        """

        if self.state is not DeliveryTaskState.PARTIALLY_SUCCEEDED:
            return ()
        if not self.published_targets:
            return ()
        return tuple(
            target.kind
            for target in self.targets
            if target.state
            in (
                DeliveryTargetState.FAILED,
                DeliveryTargetState.CANCELLED,
                DeliveryTargetState.NOT_ATTEMPTED,
            )
        )

    @property
    def can_redeliver_failed(self) -> bool:
        return bool(self.recoverable_failed_kinds)


@dataclass(frozen=True, slots=True)
class DeliverySummary:
    """One bounded, non-sensitive recent terminal summary."""

    task_id: str
    project_id: str
    sequence_id: str
    project_name: str
    purpose: str
    preset_name: str
    range_label: str
    target_names: tuple[str, ...]
    state: DeliveryTaskState
    finished_at_ms: int
    error_code: str | None = None

    def __post_init__(self) -> None:
        for field_name in (
            "task_id",
            "project_id",
            "sequence_id",
            "project_name",
            "purpose",
            "preset_name",
            "range_label",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty string")
        names = tuple(self.target_names)
        if not names or any(
            not isinstance(name, str) or not name or "/" in name or "\\" in name
            for name in names
        ):
            raise ValueError(
                "target_names must contain plain file names"
            )
        object.__setattr__(self, "target_names", names)
        if not isinstance(self.state, DeliveryTaskState):
            raise TypeError("state must be a DeliveryTaskState")
        if not self.state.is_terminal:
            raise ValueError("only a terminal task can produce a summary")
        if (
            isinstance(self.finished_at_ms, bool)
            or not isinstance(self.finished_at_ms, int)
            or self.finished_at_ms < 0
        ):
            raise ValueError("finished_at_ms must be a non-negative int")
        if self.error_code is not None and (
            not isinstance(self.error_code, str) or not self.error_code
        ):
            raise ValueError("error_code must be a non-empty string or None")


def encode_delivery_summaries(
    summaries: tuple[DeliverySummary, ...],
) -> str:
    if not isinstance(summaries, tuple) or any(
        not isinstance(summary, DeliverySummary) for summary in summaries
    ):
        raise TypeError("summaries must be a tuple of DeliverySummary values")
    payload = {
        "version": DELIVERY_SUMMARY_VERSION,
        "summaries": [
            {
                "task_id": summary.task_id,
                "project_id": summary.project_id,
                "sequence_id": summary.sequence_id,
                "project_name": summary.project_name,
                "purpose": summary.purpose,
                "preset_name": summary.preset_name,
                "range_label": summary.range_label,
                "target_names": list(summary.target_names),
                "state": summary.state.value,
                "finished_at_ms": summary.finished_at_ms,
                "error_code": summary.error_code,
            }
            for summary in summaries
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


_SUMMARY_FIELDS = frozenset(
    {
        "task_id",
        "project_id",
        "sequence_id",
        "project_name",
        "purpose",
        "preset_name",
        "range_label",
        "target_names",
        "state",
        "finished_at_ms",
        "error_code",
    }
)


def decode_delivery_summaries(text: str) -> tuple[DeliverySummary, ...]:
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError("Delivery summary document is not valid JSON") from error
    if not isinstance(payload, dict) or set(payload) != {
        "version",
        "summaries",
    }:
        raise ValueError("Delivery summary document has unexpected fields")
    if payload["version"] != DELIVERY_SUMMARY_VERSION:
        raise ValueError("Delivery summary document version is not supported")
    entries = payload["summaries"]
    if not isinstance(entries, list):
        raise ValueError("Delivery summary document summaries must be a list")
    summaries: list[DeliverySummary] = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != _SUMMARY_FIELDS:
            raise ValueError("Delivery summary entry has unexpected fields")
        names = entry["target_names"]
        if not isinstance(names, list):
            raise ValueError("Delivery summary target_names must be a list")
        summaries.append(
            DeliverySummary(
                task_id=entry["task_id"],
                project_id=entry["project_id"],
                sequence_id=entry["sequence_id"],
                project_name=entry["project_name"],
                purpose=entry["purpose"],
                preset_name=entry["preset_name"],
                range_label=entry["range_label"],
                target_names=tuple(names),
                state=DeliveryTaskState(entry["state"]),
                finished_at_ms=entry["finished_at_ms"],
                error_code=entry["error_code"],
            )
        )
    return tuple(summaries)


def prune_delivery_summaries(
    summaries: tuple[DeliverySummary, ...],
    *,
    now_ms: int,
) -> tuple[DeliverySummary, ...]:
    """Keep at most 20 summaries and at most 30 days, newest first."""

    if isinstance(now_ms, bool) or not isinstance(now_ms, int) or now_ms < 0:
        raise ValueError("now_ms must be a non-negative int")
    kept = [
        summary
        for summary in summaries
        if now_ms - summary.finished_at_ms <= DELIVERY_SUMMARY_MAX_AGE_MS
    ]
    kept.sort(key=lambda summary: summary.finished_at_ms, reverse=True)
    return tuple(kept[:DELIVERY_SUMMARY_LIMIT])


@dataclass(slots=True)
class DeliverySummaryStore:
    """Persist only bounded recent terminal summaries; never pending tasks.

    A document that cannot be read or validated is rejected without blocking
    the application: the session starts with no recent summaries and
    :attr:`unreadable_reason` carries the stable token. A rejected document is
    never rewritten by a load, so the next real terminal task replaces it
    atomically instead of the load silently discarding the user's bytes.
    """

    path: Path | None = None
    unreadable_reason: str | None = field(
        default=None,
        init=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if self.path is not None and not isinstance(self.path, Path):
            raise TypeError("summary store path must be a Path or None")

    def load(self, *, now_ms: int | None = None) -> tuple[DeliverySummary, ...]:
        if self.path is None or not self.path.exists():
            self.unreadable_reason = None
            return ()
        try:
            summaries = decode_delivery_summaries(
                self.path.read_text(encoding="utf-8")
            )
        except (OSError, UnicodeDecodeError, ValueError, TypeError):
            self.unreadable_reason = DELIVERY_SUMMARY_DOCUMENT_UNREADABLE
            return ()
        self.unreadable_reason = None
        now = _clock_ms() if now_ms is None else now_ms
        pruned = prune_delivery_summaries(summaries, now_ms=now)
        if pruned != summaries:
            self._write(pruned)
        return pruned

    def record(
        self,
        summary: DeliverySummary,
        *,
        now_ms: int | None = None,
    ) -> tuple[DeliverySummary, ...]:
        if not isinstance(summary, DeliverySummary):
            raise TypeError("summary must be a DeliverySummary")
        now = _clock_ms() if now_ms is None else now_ms
        summaries = self.load(now_ms=now)
        combined = prune_delivery_summaries(
            (summary,) + summaries,
            now_ms=now,
        )
        self._write(combined)
        return combined

    def clear(self) -> tuple[DeliverySummary, ...]:
        self._write(())
        return ()

    def _write(self, summaries: tuple[DeliverySummary, ...]) -> None:
        if self.path is None:
            return
        text = encode_delivery_summaries(summaries)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(
            f".{self.path.name}.{uuid4().hex}.tmp"
        )
        try:
            with open(temporary, "x", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except OSError:
            try:
                temporary.unlink()
            except OSError:
                pass
            raise
        self.unreadable_reason = None


class DeliveryTaskOwner:
    """Own the application-session queue and terminal summaries.

    The owner is the only writer of a delivery task identity, state and
    per-target result. Callers drive it from the exact tab runtime that runs the
    frozen plan; the owner itself never executes a backend.
    """

    def __init__(
        self,
        *,
        summary_store: DeliverySummaryStore | None = None,
        clock: object | None = None,
        task_id_factory: object | None = None,
    ) -> None:
        if summary_store is not None and not isinstance(
            summary_store, DeliverySummaryStore
        ):
            raise TypeError(
                "summary_store must be a DeliverySummaryStore or None"
            )
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable or None")
        if task_id_factory is not None and not callable(task_id_factory):
            raise TypeError("task_id_factory must be callable or None")
        self._summary_store = summary_store
        self._clock = _clock_ms if clock is None else clock
        self._task_id_factory = (
            (lambda: f"delivery-task-{uuid4().hex}")
            if task_id_factory is None
            else task_id_factory
        )
        self._tasks: dict[str, DeliveryTask] = {}
        self._order: list[str] = []
        self._scheduling_paused = False
        self._recent: tuple[DeliverySummary, ...] = (
            ()
            if summary_store is None
            else summary_store.load(now_ms=self._now())
        )

    @property
    def scheduling_paused(self) -> bool:
        return self._scheduling_paused

    @property
    def recent_summaries(self) -> tuple[DeliverySummary, ...]:
        return self._recent

    @property
    def summary_store(self) -> DeliverySummaryStore | None:
        return self._summary_store

    def _now(self) -> int:
        value = self._clock()
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("delivery clock must return a non-negative int")
        return value

    def tasks(self) -> tuple[DeliveryTask, ...]:
        """Return active, then queued, then terminal tasks in session order."""

        active = [
            task
            for task in self._tasks.values()
            if task.state.is_active
        ]
        queued = [
            self._tasks[task_id]
            for task_id in self._order
            if task_id in self._tasks
            and self._tasks[task_id].state is DeliveryTaskState.QUEUED
        ]
        terminals = sorted(
            (
                task
                for task in self._tasks.values()
                if task.state.is_terminal
            ),
            key=lambda task: task.finished_at_ms or 0,
        )
        return tuple(active) + tuple(queued) + tuple(terminals)

    def task(self, task_id: str) -> DeliveryTask | None:
        return self._tasks.get(task_id)

    def require_task(self, task_id: str) -> DeliveryTask:
        task = self._tasks.get(task_id)
        if task is None:
            raise _delivery_error(
                DeliveryIssueCode.TASK_UNAVAILABLE,
                "The delivery task is not available in this session",
                details={"task_id": task_id},
            )
        return task

    def active_task(self) -> DeliveryTask | None:
        for task in self._tasks.values():
            if task.state.is_active:
                return task
        return None

    def queued_tasks(self) -> tuple[DeliveryTask, ...]:
        return tuple(
            self._tasks[task_id]
            for task_id in self._order
            if task_id in self._tasks
            and self._tasks[task_id].state is DeliveryTaskState.QUEUED
        )

    def next_queued(self) -> DeliveryTask | None:
        if self._scheduling_paused or self.active_task() is not None:
            return None
        queued = self.queued_tasks()
        return None if not queued else queued[0]

    def set_scheduling_paused(self, paused: bool) -> None:
        if not isinstance(paused, bool):
            raise TypeError("paused must be bool")
        self._scheduling_paused = paused

    def enqueue(self, request: DeliveryFrozenRequest) -> DeliveryTask:
        if not isinstance(request, DeliveryFrozenRequest):
            raise TypeError("request must be a DeliveryFrozenRequest")
        task_id = self._task_id_factory()
        if not isinstance(task_id, str) or not task_id:
            raise ValueError(
                "task_id_factory must return a non-empty string"
            )
        if task_id in self._tasks:
            raise ValueError("delivery task ids must be unique")
        now = self._now()
        task = DeliveryTask(
            task_id=task_id,
            request=request,
            state=DeliveryTaskState.QUEUED,
            created_at_ms=now,
            updated_at_ms=now,
            targets=_initial_targets(request),
            phases=(DeliveryTaskState.QUEUED.value,),
        )
        self._tasks[task_id] = task
        self._order.append(task_id)
        return task

    def move_queued(self, task_id: str, offset: int) -> tuple[DeliveryTask, ...]:
        """Move one queued task inside the waiting order only."""

        if isinstance(offset, bool) or not isinstance(offset, int):
            raise TypeError("offset must be an int")
        task = self.require_task(task_id)
        if task.state is not DeliveryTaskState.QUEUED:
            raise _delivery_error(
                DeliveryIssueCode.TASK_STATE_INVALID,
                "Only a queued delivery task can be reordered",
                details={"task_id": task_id},
            )
        queued_ids = [item.task_id for item in self.queued_tasks()]
        index = queued_ids.index(task_id)
        target = max(0, min(len(queued_ids) - 1, index + offset))
        if target != index:
            queued_ids.insert(target, queued_ids.pop(index))
            rebuilt: list[str] = []
            queued_iter = iter(queued_ids)
            queued_remaining = set(queued_ids)
            for existing in self._order:
                if existing in queued_remaining:
                    rebuilt.append(next(queued_iter))
                else:
                    rebuilt.append(existing)
            self._order = rebuilt
        return self.queued_tasks()

    def remove_queued(self, task_id: str) -> DeliveryTask:
        """Remove one queued task without creating output or a temporary file."""

        task = self.require_task(task_id)
        if task.state is not DeliveryTaskState.QUEUED:
            raise _delivery_error(
                DeliveryIssueCode.TASK_STATE_INVALID,
                "Only a queued delivery task can be removed",
                details={"task_id": task_id},
            )
        now = self._now()
        removed = replace(
            task,
            state=DeliveryTaskState.CANCELLED,
            updated_at_ms=now,
            finished_at_ms=now,
            phases=_reached_phase(
                task.phases,
                DeliveryTaskState.CANCELLED,
            ),
            targets=tuple(
                replace(target, state=DeliveryTargetState.NOT_ATTEMPTED)
                for target in task.targets
            ),
            stale_reason="removed_from_queue",
        )
        self._tasks[task_id] = removed
        self._order.remove(task_id)
        self._record_summary(removed)
        return removed

    def mark_preflight(self, task_id: str) -> DeliveryTask:
        return self._transition(task_id, DeliveryTaskState.PREFLIGHT)

    def mark_preparing(self, task_id: str) -> DeliveryTask:
        return self._transition(task_id, DeliveryTaskState.PREPARING)

    def mark_running(self, task_id: str) -> DeliveryTask:
        return self._transition(task_id, DeliveryTaskState.RUNNING)

    def mark_cancelling(self, task_id: str) -> DeliveryTask:
        return self._transition(task_id, DeliveryTaskState.CANCELLING)

    def report_progress(
        self,
        task_id: str,
        progress: Fraction | None,
        stage: str | None = None,
    ) -> DeliveryTask:
        task = self.require_task(task_id)
        if progress is not None and (
            not isinstance(progress, Fraction)
            or isinstance(progress, bool)
            or not 0 <= progress <= 1
        ):
            raise ValueError("progress must be a Fraction in [0, 1] or None")
        if stage is not None and (not isinstance(stage, str) or not stage):
            raise ValueError("stage must be a non-empty string or None")
        updated = replace(
            task,
            progress=progress,
            stage=stage if stage is not None else task.stage,
            updated_at_ms=self._now(),
        )
        self._tasks[task_id] = updated
        return updated

    def record_target_result(
        self,
        task_id: str,
        result: DeliveryTargetResult,
    ) -> DeliveryTask:
        if not isinstance(result, DeliveryTargetResult):
            raise TypeError("result must be a DeliveryTargetResult")
        task = self.require_task(task_id)
        if task.state.is_terminal:
            raise _delivery_error(
                DeliveryIssueCode.TASK_STATE_INVALID,
                "A terminal delivery task cannot accept a target result",
                details={"task_id": task_id},
            )
        found = False
        targets: list[DeliveryTargetResult] = []
        for target in task.targets:
            if target.kind is result.kind and target.path == result.path:
                targets.append(result)
                found = True
            else:
                targets.append(target)
        if not found:
            raise _delivery_error(
                DeliveryIssueCode.TARGET_INVALID,
                "The target result does not belong to the frozen request",
                path=result.path,
                details={"task_id": task_id},
            )
        updated = replace(
            task,
            targets=tuple(targets),
            updated_at_ms=self._now(),
        )
        self._tasks[task_id] = updated
        return updated

    def record_open_result(
        self,
        task_id: str,
        target_kind: DeliveryTargetKind,
        error_code: str | None,
    ) -> DeliveryTask:
        """Record Open Output independently from publication success."""

        task = self.require_task(task_id)
        if error_code is not None and (
            not isinstance(error_code, str) or not error_code
        ):
            raise ValueError("error_code must be a non-empty string or None")
        if error_code is None:
            return task
        targets = tuple(
            replace(target, open_error_code=error_code)
            if target.kind is target_kind
            else target
            for target in task.targets
        )
        updated = replace(
            task,
            targets=targets,
            updated_at_ms=self._now(),
        )
        self._tasks[task_id] = updated
        return updated

    def finish(
        self,
        task_id: str,
        *,
        cancelled: bool = False,
        error_code: str | None = None,
        error_message: str | None = None,
        error_phase: str | None = None,
        stale_reason: str | None = None,
    ) -> DeliveryTask:
        """Close one task with an aggregate state derived from its targets."""

        task = self.require_task(task_id)
        if task.state.is_terminal:
            raise _delivery_error(
                DeliveryIssueCode.TASK_STATE_INVALID,
                "The delivery task already reached a terminal state",
                details={"task_id": task_id},
            )
        state = _aggregate_state(
            task.targets,
            cancelled=cancelled,
            stale_reason=stale_reason,
        )
        pending_state = (
            DeliveryTargetState.NOT_ATTEMPTED
            if state
            in (
                DeliveryTaskState.CANCELLED,
                DeliveryTaskState.STALE,
                DeliveryTaskState.SUCCEEDED,
            )
            else DeliveryTargetState.FAILED
        )
        targets = tuple(
            replace(
                target,
                state=(
                    target.state
                    if target.state
                    in (
                        DeliveryTargetState.PUBLISHED,
                        DeliveryTargetState.FAILED,
                        DeliveryTargetState.CANCELLED,
                        DeliveryTargetState.NOT_ATTEMPTED,
                    )
                    else pending_state
                ),
            )
            for target in task.targets
        )
        now = self._now()
        updated = replace(
            task,
            state=state,
            phases=_reached_phase(task.phases, state),
            targets=targets,
            updated_at_ms=now,
            finished_at_ms=now,
            error_code=error_code,
            error_message=error_message,
            error_phase=error_phase,
            stale_reason=stale_reason,
        )
        self._tasks[task_id] = updated
        if task_id in self._order:
            self._order.remove(task_id)
        self._record_summary(updated)
        return updated

    def fail(
        self,
        task_id: str,
        *,
        error_code: str,
        error_message: str,
        error_phase: str | None = None,
    ) -> DeliveryTask:
        """Fail a task before/while running, keeping per-target facts honest."""

        task = self.require_task(task_id)
        failed_kind = self._started_target_kind(task)
        targets = tuple(
            replace(
                target,
                state=DeliveryTargetState.NOT_ATTEMPTED,
                error_code=error_code,
                error_details=(),
            )
            if target.state is DeliveryTargetState.PENDING
            and target.kind is not failed_kind
            else target
            for target in task.targets
        )
        self._tasks[task_id] = replace(task, targets=targets)
        return self.finish(
            task_id,
            error_code=error_code,
            error_message=error_message,
            error_phase=error_phase,
        )

    def mark_stale(self, task_id: str, reason_code: str) -> DeliveryTask:
        if not isinstance(reason_code, str) or not reason_code:
            raise ValueError("reason_code must be a non-empty string")
        task = self.require_task(task_id)
        if task.state.is_terminal:
            return task
        return self.finish(task_id, stale_reason=reason_code)

    def retry(
        self,
        task_id: str,
        *,
        video_target_observation: LocalFileObservation | None,
        sidecar_target_observation: LocalFileObservation | None = None,
    ) -> DeliveryTask:
        """Re-run the original frozen request for the original target(s).

        A retry never reads the current Project, a modified preset or new
        settings: only fresh target observations are supplied, and the new task
        gets its own identity.
        """

        task = self.require_task(task_id)
        if not task.is_retryable:
            raise _delivery_error(
                DeliveryIssueCode.TASK_STATE_INVALID,
                "Only a failed or cancelled delivery task can be retried",
                details={"task_id": task_id},
            )
        layout = delivery_target_layout_for(task.request)
        request = replace_delivery_targets(
            task.request,
            layout=layout,
            video_target_observation=video_target_observation,
            sidecar_target_observation=sidecar_target_observation,
        )
        return self.enqueue(request)

    def reexport_to_new_target(
        self,
        task_id: str,
        *,
        layout: DeliveryTargetLayout,
        video_target_observation: LocalFileObservation | None,
        sidecar_target_observation: LocalFileObservation | None = None,
    ) -> DeliveryTask:
        """Deliver the same frozen version to a newly confirmed target set."""

        task = self.require_task(task_id)
        if not task.is_retryable:
            raise _delivery_error(
                DeliveryIssueCode.TASK_STATE_INVALID,
                "Only a failed or cancelled delivery can be delivered again",
                details={"task_id": task_id},
            )
        request = replace_delivery_targets(
            task.request,
            layout=layout,
            video_target_observation=video_target_observation,
            sidecar_target_observation=sidecar_target_observation,
        )
        return self.enqueue(request)

    def redeliver_failed_targets(
        self,
        task_id: str,
        *,
        layout: DeliveryTargetLayout,
        video_target_observation: LocalFileObservation | None = None,
        sidecar_target_observation: LocalFileObservation | None = None,
    ) -> DeliveryTask:
        """Create a new task that recovers only a partial delivery's failures.

        This is never automatic: it requires the caller's explicit confirmation
        of the exact failed target files, keeps the frozen Program/plan/range,
        and excludes every already-published output from the new request.
        """

        task = self.require_task(task_id)
        kinds = task.recoverable_failed_kinds
        if not kinds:
            raise _delivery_error(
                DeliveryIssueCode.TASK_STATE_INVALID,
                "Only a partially succeeded delivery with failed outputs can "
                "be recovered",
                details={"task_id": task_id},
            )
        request = refreeze_failed_targets(
            task.request,
            kinds=kinds,
            layout=layout,
            video_target_observation=video_target_observation,
            sidecar_target_observation=sidecar_target_observation,
        )
        return self.enqueue(request)

    def clear_terminal_tasks(self) -> int:
        terminal = [
            task_id
            for task_id, task in self._tasks.items()
            if task.state.is_terminal
        ]
        for task_id in terminal:
            del self._tasks[task_id]
        return len(terminal)

    def clear_recent_summaries(self) -> tuple[DeliverySummary, ...]:
        if self._summary_store is not None:
            self._recent = self._summary_store.clear()
        else:
            self._recent = ()
        return self._recent

    def _started_target_kind(
        self,
        task: DeliveryTask,
    ) -> DeliveryTargetKind | None:
        for target in task.targets:
            if target.state not in (
                DeliveryTargetState.PENDING,
                DeliveryTargetState.NOT_ATTEMPTED,
            ):
                return target.kind
        return None

    def _transition(
        self,
        task_id: str,
        state: DeliveryTaskState,
    ) -> DeliveryTask:
        task = self.require_task(task_id)
        if task.state.is_terminal:
            raise _delivery_error(
                DeliveryIssueCode.TASK_STATE_INVALID,
                "A terminal delivery task cannot change state",
                details={"task_id": task_id},
            )
        updated = replace(
            task,
            state=state,
            phases=_reached_phase(task.phases, state),
            updated_at_ms=self._now(),
        )
        self._tasks[task_id] = updated
        return updated

    def _record_summary(self, task: DeliveryTask) -> None:
        summary = summarize_task(task)
        if self._summary_store is not None:
            self._recent = self._summary_store.record(
                summary,
                now_ms=task.finished_at_ms,
            )
        else:
            self._recent = prune_delivery_summaries(
                (summary,) + self._recent,
                now_ms=task.finished_at_ms,
            )


def _aggregate_state(
    targets: tuple[DeliveryTargetResult, ...],
    *,
    cancelled: bool,
    stale_reason: str | None,
) -> DeliveryTaskState:
    if stale_reason is not None:
        return DeliveryTaskState.STALE
    states = [target.state for target in targets]
    published = states.count(DeliveryTargetState.PUBLISHED)
    failed = states.count(DeliveryTargetState.FAILED)
    cancelled_count = states.count(DeliveryTargetState.CANCELLED)
    pending = states.count(DeliveryTargetState.PENDING) + states.count(
        DeliveryTargetState.NOT_ATTEMPTED
    )
    if published == len(states):
        return DeliveryTaskState.SUCCEEDED
    if published and (failed or cancelled_count or pending):
        return DeliveryTaskState.PARTIALLY_SUCCEEDED
    if failed:
        return DeliveryTaskState.FAILED
    if cancelled or cancelled_count:
        return DeliveryTaskState.CANCELLED
    return DeliveryTaskState.FAILED


def summarize_task(task: DeliveryTask) -> DeliverySummary:
    """Project one terminal task into the bounded recent-summary shape."""

    if not isinstance(task, DeliveryTask):
        raise TypeError("task must be a DeliveryTask")
    if not task.state.is_terminal:
        raise ValueError("only a terminal task can be summarized")
    request = task.request
    range_label = (
        "full"
        if request.requested_range == _full_range(request)
        else (
            f"range:"
            f"{_frame_index(request.requested_range.start, request)}-"
            f"{_frame_index(request.requested_range.end, request)}"
        )
    )
    assert task.finished_at_ms is not None
    return DeliverySummary(
        task_id=task.task_id,
        project_id=request.project_id,
        sequence_id=request.sequence_id,
        project_name=request.project_name,
        purpose=request.purpose.value,
        preset_name=request.preset_name,
        range_label=range_label,
        target_names=tuple(
            Path(target.path).name for target in task.targets
        ),
        state=task.state,
        finished_at_ms=task.finished_at_ms,
        error_code=task.error_code,
    )


def _full_range(request: DeliveryFrozenRequest):
    from movix.core import Time, TimeRange

    return TimeRange.from_start_end(Time.zero(), request.summary.program_end)


def _frame_index(value, request: DeliveryFrozenRequest) -> int:
    position = value.to_fraction() * Fraction(
        request.summary.edit_rate.numerator,
        request.summary.edit_rate.denominator,
    )
    return -(-position.numerator // position.denominator)


def _clock_ms() -> int:
    return int(time.time() * 1000)


__all__ = [
    "DELIVERY_SUMMARY_LIMIT",
    "DELIVERY_SUMMARY_MAX_AGE_MS",
    "DeliverySummary",
    "DeliverySummaryStore",
    "DeliveryTargetKind",
    "DeliveryTargetResult",
    "DeliveryTargetState",
    "DeliveryTask",
    "DeliveryTaskOwner",
    "DeliveryTaskState",
    "decode_delivery_summaries",
    "encode_delivery_summaries",
    "prune_delivery_summaries",
    "summarize_task",
]
