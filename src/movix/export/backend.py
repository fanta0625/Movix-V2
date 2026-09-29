from __future__ import annotations

import stat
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
class ExportTargetObservation:
    """Immutable facts about one Export target at overwrite confirmation time.

    The observation binds the canonical target path, whether it existed, and a
    filesystem object identity (device plus file id) together with the size and
    metadata timestamps reported by the platform. It reliably detects deletion,
    recreation, replacement, regular-file/directory changes and metadata or
    content modification within the platform's ``stat`` resolution. It does not
    hash content: an in-place rewrite that restores the exact size and
    timestamps cannot be distinguished from the observed object.
    """

    target_path: str
    existed: bool
    device: int | None = None
    file_id: int | None = None
    size: int | None = None
    mtime_ns: int | None = None
    ctime_ns: int | None = None
    is_file: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.target_path, str) or not self.target_path:
            raise ValueError("ExportTargetObservation target_path must be non-empty")
        if not isinstance(self.existed, bool):
            raise TypeError("ExportTargetObservation existed must be bool")
        if not isinstance(self.is_file, bool):
            raise TypeError("ExportTargetObservation is_file must be bool")
        if not self.existed:
            if self.is_file:
                raise ValueError("a missing target cannot be a regular file")
            if any(
                value is not None
                for value in (
                    self.device,
                    self.file_id,
                    self.size,
                    self.mtime_ns,
                    self.ctime_ns,
                )
            ):
                raise ValueError("a missing target cannot carry identity facts")
            return
        for field_name, value in (
            ("device", self.device),
            ("file_id", self.file_id),
            ("size", self.size),
            ("mtime_ns", self.mtime_ns),
            ("ctime_ns", self.ctime_ns),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(
                    f"ExportTargetObservation {field_name} must be an integer"
                )

    @classmethod
    def observe(cls, target_path: str | Path) -> "ExportTargetObservation":
        """Capture the current target facts without creating or replacing data."""
        resolved = Path(target_path).resolve()
        try:
            status = resolved.stat()
        except FileNotFoundError:
            return cls(str(resolved), existed=False)
        return cls(
            target_path=str(resolved),
            existed=True,
            device=status.st_dev,
            file_id=status.st_ino,
            size=status.st_size,
            mtime_ns=status.st_mtime_ns,
            ctime_ns=status.st_ctime_ns,
            is_file=stat.S_ISREG(status.st_mode),
        )

    @property
    def identity_key(self) -> str | None:
        if not self.existed or self.device is None or self.file_id is None:
            return None
        return f"object:{self.device}:{self.file_id}"

    def stale_reason(self) -> str | None:
        """Return a stable reason when the target no longer matches, else None."""
        resolved = Path(self.target_path)
        try:
            status = resolved.stat()
        except FileNotFoundError:
            return None if not self.existed else "missing"
        except OSError:
            return "unreadable"
        if not self.existed:
            return "appeared"
        if not stat.S_ISREG(status.st_mode):
            return "type_changed"
        if self.device != status.st_dev or self.file_id != status.st_ino:
            return "identity_changed"
        if self.size != status.st_size:
            return "size_changed"
        if self.mtime_ns != status.st_mtime_ns:
            return "mtime_changed"
        if self.ctime_ns != status.st_ctime_ns:
            return "ctime_changed"
        return None

    def matches_current(self) -> bool:
        return self.stale_reason() is None


@dataclass(frozen=True, slots=True)
class ExportBackendRequest:
    job_id: str
    plan: ExportPlan
    spec: ResolvedEncodingSpec
    target_path: str
    replace_existing: bool
    target_observation: ExportTargetObservation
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
        if not isinstance(self.target_observation, ExportTargetObservation):
            raise TypeError(
                "ExportBackendRequest target_observation must be an "
                "ExportTargetObservation"
            )
        if self.target_observation.target_path != str(Path(self.target_path).resolve()):
            raise ValueError(
                "ExportBackendRequest target_observation must describe target_path"
            )
        if self.replace_existing and not self.target_observation.existed:
            raise ValueError(
                "replace authorization requires an observed existing target"
            )
        if not isinstance(self.execution_policy, ExecutionPolicy):
            raise TypeError(
                "ExportBackendRequest execution_policy must be an ExecutionPolicy"
            )


def _validate_export_target(
    target_path: str,
    *,
    replace_existing: bool,
    observation: ExportTargetObservation | None = None,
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
    if observation is not None:
        if observation.target_path != str(target):
            raise _export_backend_error(
                ExportBackendErrorCode.TARGET_STALE,
                "Export target observation does not describe the frozen target",
                ExportPhase.PREFLIGHT,
                path=str(target),
                details={"reason": "observation_path_mismatch"},
            )
        reason = observation.stale_reason()
        if reason is not None:
            raise _export_backend_error(
                ExportBackendErrorCode.TARGET_STALE,
                "Export target changed after the overwrite confirmation",
                ExportPhase.PREFLIGHT,
                path=str(target),
                details={
                    "reason": reason,
                    "confirmed_existed": observation.existed,
                },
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
    "ExportTargetObservation",
    "OutputValidationReport",
    "PyAVSourceRevisionObserver",
    "export_with_pyav",
    "inspect_pyav_capability",
]
