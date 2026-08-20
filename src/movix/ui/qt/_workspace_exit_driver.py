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
    ContinueWorkspaceLifecycleRequest,
    WorkspaceCommandContinuation,
    WorkspaceCommandResult,
    WorkspaceCommandRouter,
)
from movix.app.workspace_commands import _WorkspaceDiagnosticCorrelation


class _ExitJobKind(Enum):
    PRIMARY = "primary"
    RETURN = "return"


@dataclass(frozen=True, slots=True)
class _ExitJob:
    kind: _ExitJobKind
    correlation: _WorkspaceDiagnosticCorrelation


class _WorkspaceExitDriver:
    """Run pure Router resumes off-thread and poll their results on the GUI thread."""

    def __init__(
        self,
        parent: QObject,
        *,
        state_callback: Callable[[], None],
        result_callback: Callable[[_ExitJob, WorkspaceCommandResult], None],
        error_callback: Callable[[_ExitJob, BaseException], None],
        idle_callback: Callable[[], None],
        interval_ms: int = 25,
    ) -> None:
        self._state_callback = state_callback
        self._result_callback = result_callback
        self._error_callback = error_callback
        self._idle_callback = idle_callback
        self._executor: ThreadPoolExecutor | None = None
        self._futures: dict[
            _ExitJobKind, tuple[_ExitJob, Future[WorkspaceCommandResult]]
        ] = {}
        self._timer = QTimer(parent)
        self._timer.setInterval(interval_ms)
        self._timer.setSingleShot(False)
        self._timer.timeout.connect(self._poll)

    @property
    def primary_active(self) -> bool:
        return _ExitJobKind.PRIMARY in self._futures

    @property
    def return_active(self) -> bool:
        return _ExitJobKind.RETURN in self._futures

    @property
    def active(self) -> bool:
        return bool(self._futures)

    def begin_monitoring(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def submit(
        self,
        kind: _ExitJobKind,
        router: WorkspaceCommandRouter,
        continuation: WorkspaceCommandContinuation,
        request: ContinueWorkspaceLifecycleRequest,
        correlation: _WorkspaceDiagnosticCorrelation,
    ) -> None:
        if kind in self._futures:
            raise RuntimeError(f"Exit {kind.value} worker is already active")
        if kind is _ExitJobKind.PRIMARY and self.primary_active:
            raise RuntimeError("only one primary Exit executor is allowed")
        executor = self._ensure_executor()
        job = _ExitJob(kind, correlation)
        self._futures[kind] = (
            job,
            executor.submit(
                _continue_router,
                router,
                continuation,
                request,
            ),
        )
        self.begin_monitoring()

    def end_transaction_if_idle(self) -> None:
        if self.active:
            return
        self._timer.stop()
        executor = self._executor
        self._executor = None
        if executor is not None:
            # ``active`` is already false, so joining here cannot wait on user
            # I/O.  It does guarantee that one completed Exit transaction does
            # not leak an idle worker into the next window/runtime generation.
            executor.shutdown(wait=True, cancel_futures=True)

    def _ensure_executor(self) -> ThreadPoolExecutor:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=2,
                thread_name_prefix="movix-workspace-exit",
            )
        return self._executor

    def _poll(self) -> None:
        self._state_callback()
        completed = tuple(
            (kind, job, future)
            for kind, (job, future) in self._futures.items()
            if future.done()
        )
        for kind, job, future in completed:
            self._futures.pop(kind, None)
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
            self._idle_callback()


def _continue_router(
    router: WorkspaceCommandRouter,
    continuation: WorkspaceCommandContinuation,
    request: ContinueWorkspaceLifecycleRequest,
) -> WorkspaceCommandResult:
    return router.continue_pending(
        continuation=continuation,
        payload=request,
    )
