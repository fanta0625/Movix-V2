from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .errors import (
    ExportBackendErrorCode,
    ExportPhase,
    _export_backend_error,
)
from .models import ExportPlan, SourceMediaRevision
from .models import SourceRevisionRequest
from .profiles import SourceColorPolicy
from .resolving import (
    CapabilityReport,
    ExecutionPolicy,
    ResolvedEncodingSpec,
)
from .validation import SourceColorAssumption


@dataclass(frozen=True, slots=True)
class ExportBackendRequest:
    job_id: str
    plan: ExportPlan
    spec: ResolvedEncodingSpec
    target_path: str
    replace_existing: bool
    execution_policy: ExecutionPolicy = ExecutionPolicy()

    def __post_init__(self) -> None:
        if not isinstance(self.job_id, str) or not self.job_id:
            raise ValueError("ExportBackendRequest job_id must be non-empty")
        if not isinstance(self.plan, ExportPlan):
            raise TypeError("ExportBackendRequest plan must be an ExportPlan")
        if not isinstance(self.spec, ResolvedEncodingSpec):
            raise TypeError("ExportBackendRequest spec must be a ResolvedEncodingSpec")
        if not isinstance(self.target_path, str) or not self.target_path:
            raise ValueError("ExportBackendRequest target_path must be non-empty")
        if not isinstance(self.replace_existing, bool):
            raise TypeError("ExportBackendRequest replace_existing must be bool")
        if not isinstance(self.execution_policy, ExecutionPolicy):
            raise TypeError(
                "ExportBackendRequest execution_policy must be an ExecutionPolicy"
            )


def _validate_export_target(
    target_path: str,
    *,
    replace_existing: bool,
) -> Path:
    """Validate one frozen target without creating or replacing filesystem data."""
    target = Path(target_path).resolve()
    if target.suffix.lower() != ".mp4" or not target.parent.is_dir():
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_INVALID,
            "Export target must be an MP4 in an existing directory",
            ExportPhase.PREFLIGHT,
            path=str(target),
        )
    if target.exists() and not target.is_file():
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_INVALID,
            "Export target exists but is not a regular file",
            ExportPhase.PREFLIGHT,
            path=str(target),
        )
    if target.exists() and not replace_existing:
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_EXISTS,
            "Export target already exists and replace was not authorized",
            ExportPhase.PREFLIGHT,
            path=str(target),
        )
    return target


@dataclass(frozen=True, slots=True)
class OutputValidationReport:
    container: str
    video_codec: str
    audio_codec: str | None
    width: int
    height: int
    decoded_video_frame_count: int
    expected_video_frame_count: int
    decoded_audio_sample_count: int
    expected_audio_sample_count: int
    audio_tail_error_samples: int
    first_video_pts: int
    video_pts_strictly_increasing: bool
    output_pixel_format: str
    color_primaries: str
    color_transfer: str
    color_matrix: str
    color_range: str
    sample_aspect_ratio: str
    faststart: bool
    fragmented: bool


@dataclass(frozen=True, slots=True)
class ExportReceipt:
    job_id: str
    target_path: str
    spec: ResolvedEncodingSpec
    source_revisions: tuple[SourceMediaRevision, ...]
    validation: OutputValidationReport
    output_size_bytes: int
    elapsed_seconds: float
    peak_buffer_bytes: int
    color_assumptions: tuple[SourceColorAssumption, ...] = ()

    def __post_init__(self) -> None:
        revisions = tuple(self.source_revisions)
        if any(not isinstance(value, SourceMediaRevision) for value in revisions):
            raise TypeError("ExportReceipt source_revisions contain an invalid value")
        object.__setattr__(self, "source_revisions", revisions)
        assumptions = tuple(self.color_assumptions)
        if any(
            not isinstance(value, SourceColorAssumption) for value in assumptions
        ):
            raise TypeError(
                "ExportReceipt color_assumptions contain an invalid value"
            )
        object.__setattr__(self, "color_assumptions", assumptions)

    @property
    def source_color_policy(self) -> SourceColorPolicy:
        return self.spec.source_color_policy


class PyAVSourceRevisionObserver:
    """Strict local-file/PyAV observer for one export job identity."""

    def __init__(self, job_id: str) -> None:
        from ._pyav_backend import PyAVSourceRevisionObserver as _Observer

        self._implementation = _Observer(job_id)

    def observe(
        self,
        request: SourceRevisionRequest,
    ) -> SourceMediaRevision:
        return self._implementation.observe(request)


def inspect_pyav_capability(spec: ResolvedEncodingSpec) -> CapabilityReport:
    from ._pyav_backend import inspect_pyav_capability as _inspect

    return _inspect(spec)


def export_with_pyav(
    request: ExportBackendRequest,
    *,
    cancelled: Callable[[], bool] | None = None,
    phase_changed: Callable[[ExportPhase], None] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> ExportReceipt:
    from ._pyav_backend import export_with_pyav as _export

    return _export(
        request,
        cancelled=cancelled,
        phase_changed=phase_changed,
        progress=progress,
    )


__all__ = [
    "ExportBackendRequest",
    "ExportReceipt",
    "OutputValidationReport",
    "PyAVSourceRevisionObserver",
    "export_with_pyav",
    "inspect_pyav_capability",
]
