from __future__ import annotations

from threading import Condition
from time import monotonic

from .backend import ExportBackendRequest, ExportReceipt, OutputValidationReport
from .coordinator import ExportCallbacks
from .errors import ExportBackendError, ExportBackendErrorCode, ExportPhase


class FakeExportBackend:
    """Controllable synchronous fake for coordinator and Qt lifecycle tests."""

    def __init__(self, *, auto_complete: bool = True) -> None:
        self._auto_complete = auto_complete
        self._condition = Condition()
        self._requests: list[ExportBackendRequest] = []
        self._active: dict[str, tuple[ExportBackendRequest, ExportCallbacks]] = {}
        self._actions: dict[str, ExportBackendError | bool] = {}
        self._hold_preflight = False
        self._waiting_preflight: set[str] = set()
        self._released_preflight: set[str] = set()
        self._closed = False

    @property
    def requests(self) -> tuple[ExportBackendRequest, ...]:
        with self._condition:
            return tuple(self._requests)

    @property
    def retained_job_count(self) -> int:
        with self._condition:
            return len(self._active)

    @property
    def is_closed(self) -> bool:
        with self._condition:
            return self._closed

    def run(
        self,
        request: ExportBackendRequest,
        callbacks: ExportCallbacks,
    ) -> ExportReceipt:
        with self._condition:
            if self._closed:
                raise RuntimeError("FakeExportBackend is closed")
            self._requests.append(request)
            self._active[request.job_id] = (request, callbacks)
            self._condition.notify_all()
        try:
            callbacks.phase_changed(ExportPhase.PREFLIGHT)
            self._await_preflight_release(request.job_id)
            if callbacks.cancelled():
                raise _cancelled(request)
            callbacks.phase_changed(ExportPhase.RENDER)
            if self._auto_complete:
                callbacks.progress(
                    request.plan.video_frame_count,
                    request.plan.audio_frame_count if request.plan.has_audio_stream else 0,
                )
                return _receipt(request)
            with self._condition:
                while request.job_id not in self._actions:
                    self._condition.wait()
                action = self._actions.pop(request.job_id)
            if isinstance(action, ExportBackendError):
                raise action
            if callbacks.cancelled():
                raise _cancelled(request)
            callbacks.progress(
                request.plan.video_frame_count,
                request.plan.audio_frame_count if request.plan.has_audio_stream else 0,
            )
            return _receipt(request)
        finally:
            with self._condition:
                self._active.pop(request.job_id, None)
                self._actions.pop(request.job_id, None)
                self._condition.notify_all()

    def emit_progress(
        self,
        job_id: str,
        *,
        completed_video_frames: int,
        completed_audio_frames: int,
    ) -> None:
        with self._condition:
            callbacks = self._active[job_id][1]
        callbacks.progress(completed_video_frames, completed_audio_frames)

    def complete(self, job_id: str) -> None:
        with self._condition:
            if job_id not in self._active:
                raise KeyError(job_id)
            self._actions[job_id] = True
            self._condition.notify_all()

    def fail(self, job_id: str, error: ExportBackendError) -> None:
        with self._condition:
            if job_id not in self._active:
                raise KeyError(job_id)
            self._actions[job_id] = error
            self._condition.notify_all()

    def wait_until_running(self, *, timeout: float = 2.0) -> str:
        deadline = monotonic() + timeout
        with self._condition:
            while not self._active:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError("fake export job did not start")
                self._condition.wait(remaining)
            return next(iter(self._active))

    def hold_at_preflight(self) -> None:
        """Keep every later job in preflight until it is released.

        A real backend spends this stretch resolving its encoding plan and
        opening media/encoder resources, so a test can observe the production
        ``preparing`` delivery stage instead of guessing at its timing.
        """

        with self._condition:
            self._hold_preflight = True

    def wait_until_preflight(self, *, timeout: float = 2.0) -> str:
        deadline = monotonic() + timeout
        with self._condition:
            while not self._waiting_preflight:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        "fake export job did not reach preflight"
                    )
                self._condition.wait(remaining)
            return next(iter(self._waiting_preflight))

    def release_preflight(self, job_id: str) -> None:
        with self._condition:
            if job_id not in self._waiting_preflight:
                raise KeyError(job_id)
            self._released_preflight.add(job_id)
            self._condition.notify_all()

    def _await_preflight_release(self, job_id: str) -> None:
        with self._condition:
            if not self._hold_preflight:
                return
            self._waiting_preflight.add(job_id)
            self._condition.notify_all()
            while (
                job_id not in self._released_preflight
                and job_id not in self._actions
                and not self._closed
            ):
                self._condition.wait()
            self._released_preflight.discard(job_id)
            self._waiting_preflight.discard(job_id)

    def cancel(self, job_id: str) -> None:
        with self._condition:
            if job_id in self._active:
                self._actions[job_id] = _cancelled(self._active[job_id][0])
                self._condition.notify_all()

    def close(self) -> None:
        with self._condition:
            self._closed = True
            for job_id, (request, _) in self._active.items():
                self._actions[job_id] = _cancelled(request)
            self._condition.notify_all()


def _cancelled(request: ExportBackendRequest) -> ExportBackendError:
    return ExportBackendError(
        ExportBackendErrorCode.CANCELLED,
        "Export was cancelled by the fake backend",
        ExportPhase.RENDER,
        path=request.target_path,
    )


def _receipt(request: ExportBackendRequest) -> ExportReceipt:
    plan = request.plan
    spec = request.spec
    return ExportReceipt(
        job_id=request.job_id,
        target_path=request.target_path,
        spec=spec,
        source_revisions=(),
        validation=OutputValidationReport(
            container="mp4",
            video_codec="h264",
            audio_codec="aac" if plan.has_audio_stream else None,
            width=spec.width,
            height=spec.height,
            decoded_video_frame_count=plan.video_frame_count,
            expected_video_frame_count=plan.video_frame_count,
            decoded_audio_sample_count=(
                plan.audio_frame_count if plan.has_audio_stream else 0
            ),
            expected_audio_sample_count=(
                plan.audio_frame_count if plan.has_audio_stream else 0
            ),
            audio_tail_error_samples=0,
            first_video_pts=0,
            video_pts_strictly_increasing=True,
            output_pixel_format="yuv420p",
            color_primaries="bt709",
            color_transfer="bt709",
            color_matrix="bt709",
            color_range="limited",
            sample_aspect_ratio="1:1",
            faststart=True,
            fragmented=False,
        ),
        output_size_bytes=1,
        elapsed_seconds=0.0,
        peak_buffer_bytes=0,
    )


__all__ = ["FakeExportBackend"]
