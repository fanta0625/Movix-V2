from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
from typing import Callable

try:
    from PySide6.QtCore import QObject, QTimer
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    WorkspaceCommandContinuation,
    WorkspaceCommandInvocation,
    WorkspaceCommandResult,
    WorkspaceCommandRouter,
)
from movix.app.workspace_commands import _WorkspaceDiagnosticCorrelation


class _LifecycleJobKind(Enum):
    DISPATCH = "dispatch"
    CONTINUE = "continue"


@dataclass(frozen=True, slots=True)
class _LifecycleJob:
    flow_id: str
    kind: _LifecycleJobKind
    correlation: _WorkspaceDiagnosticCorrelation


class _WorkspaceLifecycleDriver:
    """Execute Router lifecycle work off-thread and deliver it on Qt's thread."""

    def __init__(
        self,
        parent: QObject,
        *,
        result_callback: Callable[[_LifecycleJob, WorkspaceCommandResult], None],
        error_callback: Callable[[_LifecycleJob, BaseException], None],
        idle_callback: Callable[[], None],
        interval_ms: int = 15,
        max_workers: int = 4,
    ) -> None:
        self._result_callback = result_callback
        self._error_callback = error_callback
        self._idle_callback = idle_callback
        self._max_workers = max_workers
        self._executor: ThreadPoolExecutor | None = None
        self._futures: dict[str, tuple[_LifecycleJob, Future[WorkspaceCommandResult]]] = {}
        self._timer = QTimer(parent)
        self._timer.setInterval(interval_ms)
        self._timer.setSingleShot(False)
        self._timer.timeout.connect(self._poll)
        self._shutdown = False

    @property
    def active(self) -> bool:
        return bool(self._futures)

    @property
    def active_count(self) -> int:
        return len(self._futures)

    def contains(self, flow_id: str) -> bool:
        return flow_id in self._futures

    def submit_dispatch(
        self,
        flow_id: str,
        router: WorkspaceCommandRouter,
        invocation: WorkspaceCommandInvocation,
        correlation: _WorkspaceDiagnosticCorrelation,
    ) -> None:
        self._ensure_can_submit(flow_id)
        executor = self._ensure_executor()
        self._submit(
            _LifecycleJob(flow_id, _LifecycleJobKind.DISPATCH, correlation),
            executor.submit(router.dispatch, invocation),
        )

    def submit_continue(
        self,
        flow_id: str,
        router: WorkspaceCommandRouter,
        continuation: WorkspaceCommandContinuation,
        request: object,
        correlation: _WorkspaceDiagnosticCorrelation,
    ) -> None:
        self._ensure_can_submit(flow_id)
        executor = self._ensure_executor()
        self._submit(
            _LifecycleJob(flow_id, _LifecycleJobKind.CONTINUE, correlation),
            executor.submit(
                router.continue_pending,
                continuation=continuation,
                payload=request,
            ),
        )

    def shutdown_if_idle(self) -> bool:
        if self.active:
            return False
        if not self._shutdown:
            self._shutdown = True
            self.release_if_idle()
        return True

    def release_if_idle(self) -> bool:
        if self.active:
            return False
        self._timer.stop()
        executor = self._executor
        self._executor = None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
        return True

    def _submit(
        self,
        job: _LifecycleJob,
        future: Future[WorkspaceCommandResult],
    ) -> None:
        self._futures[job.flow_id] = (job, future)
        if not self._timer.isActive():
            self._timer.start()

    def _ensure_can_submit(self, flow_id: str) -> None:
        if self._shutdown:
            raise RuntimeError("Workspace lifecycle driver is shut down")
        if flow_id in self._futures:
            raise RuntimeError("Workspace lifecycle flow already has active work")

    def _ensure_executor(self) -> ThreadPoolExecutor:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=self._max_workers,
                thread_name_prefix="movix-workspace-lifecycle",
            )
        return self._executor

    def _poll(self) -> None:
        completed = tuple(
            (flow_id, job, future)
            for flow_id, (job, future) in self._futures.items()
            if future.done()
        )
        for flow_id, job, future in completed:
            self._futures.pop(flow_id, None)
            try:
                result = future.result()
            except BaseException as error:
                self._error_callback(job, error)
            else:
                try:
                    self._result_callback(job, result)
                except BaseException as error:
                    self._error_callback(job, error)
        if not self._futures:
            self._timer.stop()
            self._idle_callback()
