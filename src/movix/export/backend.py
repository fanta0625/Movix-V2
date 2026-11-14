from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from movix.core import LocalFileObservation

from .errors import (
    ExportBackendErrorCode,
    ExportPhase,
    _export_backend_error,
)
from .models import ExportPlan, SourceMediaRevision
from .models import SourceRevisionRequest
from .profiles import SourceColorPolicy
from .report import ExportPublicationReport
from .resolving import (
    CapabilityReport,
    ExecutionPolicy,
    ResolvedEncodingSpec,
)
from .target_observation import local_file_publication_issue
from .validation import SourceColorAssumption


@dataclass(frozen=True, slots=True)
class ExportBackendRequest:
    job_id: str
    plan: ExportPlan
    spec: ResolvedEncodingSpec
    target_path: str
    target_observation: LocalFileObservation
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
        if not isinstance(self.target_observation, LocalFileObservation):
            raise TypeError(
                "ExportBackendRequest target_observation must be a "
                "LocalFileObservation"
            )
        if self.target_observation.canonical_path != str(
            Path(self.target_path).resolve()
        ):
            raise ValueError(
                "ExportBackendRequest target_observation must describe "
                "target_path"
            )
        if not isinstance(self.execution_policy, ExecutionPolicy):
            raise TypeError(
                "ExportBackendRequest execution_policy must be an ExecutionPolicy"
            )


def _validate_export_target(
    target_path: str,
    *,
    observation: LocalFileObservation,
    plan: ExportPlan,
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
    if observation.canonical_path != str(target):
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_STALE,
            "Export target observation does not describe the frozen target",
            ExportPhase.PREFLIGHT,
            path=str(target),
            details={"reason": "observation_path_mismatch"},
        )
    issue = local_file_publication_issue(observation)
    if issue is not None:
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_STALE,
            "Export target changed after the overwrite confirmation",
            ExportPhase.PREFLIGHT,
            path=str(target),
            details={
                "reason": issue.value,
                "confirmed_existed": observation.existed,
            },
        )
    if observation.existed and not observation.is_regular_file:
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_INVALID,
            "Export target exists but is not a regular file",
            ExportPhase.PREFLIGHT,
            path=str(target),
        )
    for source in plan.source_revision_requests:
        source_path = Path(source.media_target.normalized_absolute_path)
        try:
            is_source = source_path.resolve() == target
        except (OSError, RuntimeError) as error:
            raise _export_backend_error(
                ExportBackendErrorCode.TARGET_INVALID,
                "Export cannot verify target separation from source media",
                ExportPhase.PREFLIGHT,
                path=str(target),
                details={"reason": "source_path_unresolvable"},
                diagnostics=(str(error),),
            ) from error
        if is_source:
            raise _export_backend_error(
                ExportBackendErrorCode.TARGET_INVALID,
                "Export target must not replace its source media",
                ExportPhase.PREFLIGHT,
                path=str(target),
                details={"reason": "target_is_source_media"},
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
    publication: ExportPublicationReport | None = None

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

    def observe_file_facts(
        self,
        request: SourceRevisionRequest,
    ) -> tuple[str, str | None, int, int]:
        """Return ``(canonical_path, identity, size, mtime_ns)`` without opening.

        This is the cheap revision fact a render step re-proves at every
        consumption checkpoint; the container-level ``observe`` stays the
        separate, interval-spaced check. Both describe the same local file, so
        a caller never has to invent its own stat comparison.
        """

        return self._implementation.observe_file_facts(request)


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
