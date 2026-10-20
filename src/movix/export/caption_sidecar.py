"""Independent SRT sidecar delivery.

Owner: movix.export. The sidecar carries only canonical text and exact program
time: it never claims to carry the track's visual style, and its readiness is
evaluated independently from burn-in font reliability.

Publication reuses the existing Export boundary: a unique same-directory
temporary file, explicit overwrite/observation authorization, fsync, and the
single atomic publish helper. A cancelled or failed publication leaves no
partial file. The video and the SRT are independent files: this module makes no
cross-file atomic claim.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    EntityId,
    FrameRate,
    Project,
    Time,
    TimeRange,
    caption_milliseconds_for_time,
)
from movix.core._local_file_observation import LocalFileObservation

from ._publication import build_failure_report, publish_target
from .errors import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportPhase,
    _export_backend_error,
)
from .report import ExportPublicationReport
from .target_observation import observe_local_file

__all__ = (
    "CaptionSidecarPlan",
    "CaptionSidecarReceipt",
    "build_caption_sidecar_plan",
    "export_caption_sidecar",
    "format_srt_cues",
)


@dataclass(frozen=True, slots=True)
class CaptionSidecarPlan:
    """One frozen SRT delivery: exact cues, target and target observation."""

    job_id: EntityId
    project_id: EntityId
    timeline_id: EntityId
    project_revision: int
    track_id: EntityId
    language: CaptionLanguage
    edit_rate: FrameRate
    cues: tuple[CaptionCue, ...]
    target_path: str
    target_observation: LocalFileObservation

    def __post_init__(self) -> None:
        for field_name in ("job_id", "project_id", "timeline_id", "track_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty EntityId")
        if (
            isinstance(self.project_revision, bool)
            or not isinstance(self.project_revision, int)
            or self.project_revision < 0
        ):
            raise ValueError("project_revision must be a non-negative int")
        if not isinstance(self.language, CaptionLanguage):
            raise TypeError("language must be a CaptionLanguage")
        if not isinstance(self.edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        if not isinstance(self.cues, tuple) or any(
            not isinstance(cue, CaptionCue) for cue in self.cues
        ):
            raise TypeError("cues must be a tuple of CaptionCue values")
        if not self.cues:
            raise ValueError("a sidecar plan requires at least one cue")
        if not isinstance(self.target_path, str) or not self.target_path:
            raise ValueError("target_path must be a non-empty string")
        if not isinstance(self.target_observation, LocalFileObservation):
            raise TypeError(
                "target_observation must be a LocalFileObservation"
            )
        if Path(self.target_path).resolve() != Path(
            self.target_observation.canonical_path
        ).resolve():
            raise ValueError(
                "target_observation must describe the exact sidecar target"
            )


@dataclass(frozen=True, slots=True)
class CaptionSidecarReceipt:
    job_id: EntityId
    target_path: str
    track_id: EntityId
    language: CaptionLanguage
    cue_count: int
    size_bytes: int
    publication: ExportPublicationReport


def build_caption_sidecar_plan(
    project: Project,
    *,
    job_id: EntityId,
    project_revision: int,
    target_path: str,
    target_observation: LocalFileObservation,
) -> CaptionSidecarPlan:
    """Freeze the current main Caption Track into a sidecar plan.

    A missing explicit main selection, an empty track or an unrepresentable
    target is a typed failure; nothing is guessed and no file is touched.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    track_id = project.sequence.main_caption_track_id
    if track_id is None:
        raise _export_backend_error(
            ExportBackendErrorCode.CAPTION_NO_MAIN_TRACK,
            "No main Caption Track is explicitly selected",
            ExportPhase.PREFLIGHT,
            details={"reason": "caption_no_main_track"},
        )
    track = project.timeline.get_track(track_id)
    if track.caption is None:
        raise _export_backend_error(
            ExportBackendErrorCode.CAPTION_NO_MAIN_TRACK,
            "The main Caption Track selection is not a Caption Track",
            ExportPhase.PREFLIGHT,
            entity_id=track_id,
            details={"reason": "caption_no_main_track"},
        )
    if not track.caption.cues:
        raise _export_backend_error(
            ExportBackendErrorCode.CAPTION_NO_CUES,
            "The main Caption Track has no cues to deliver",
            ExportPhase.PREFLIGHT,
            entity_id=track_id,
            details={"reason": "caption_no_cues"},
        )
    target = Path(target_path)
    if target.suffix.lower() != ".srt":
        raise _export_backend_error(
            ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE,
            "An SRT sidecar target must end with .srt",
            ExportPhase.PREFLIGHT,
            path=target_path,
            details={"reason": "caption_sidecar_target_invalid"},
        )
    return CaptionSidecarPlan(
        job_id=job_id,
        project_id=project.id,
        timeline_id=project.timeline.id,
        project_revision=project_revision,
        track_id=track_id,
        language=track.caption.language,
        edit_rate=project.sequence.program_settings.edit_rate,
        cues=tuple(track.caption.cues),
        target_path=target_path,
        target_observation=target_observation,
    )


def _format_timestamp(time: Time) -> str:
    milliseconds = caption_milliseconds_for_time(time)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_srt_cues(cues: tuple[CaptionCue, ...]) -> str:
    """Encode cues as canonical UTF-8 SRT: text and exact time only."""

    if not isinstance(cues, tuple) or any(
        not isinstance(cue, CaptionCue) for cue in cues
    ):
        raise TypeError("cues must be a tuple of CaptionCue values")
    blocks: list[str] = []
    for index, cue in enumerate(cues, start=1):
        blocks.append(
            f"{index}\n"
            f"{_format_timestamp(cue.start)} --> "
            f"{_format_timestamp(cue.end)}\n"
            f"{cue.text}\n"
        )
    return "\n".join(blocks)


def _validate_written_text(text: str, cues: tuple[CaptionCue, ...]) -> None:
    """Check the writer output against its frozen input without a second parser."""

    blocks = [block for block in text.split("\n\n") if block.strip()]
    if len(blocks) != len(cues):
        raise _export_backend_error(
            ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE,
            "The SRT writer did not produce one block per cue",
            ExportPhase.VERIFY,
            details={"reason": "caption_sidecar_roundtrip_mismatch"},
        )
    for block, cue in zip(blocks, cues):
        lines = block.strip("\n").split("\n")
        if len(lines) < 3:
            raise _export_backend_error(
                ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE,
                "An SRT block is incomplete",
                ExportPhase.VERIFY,
                details={"reason": "caption_sidecar_roundtrip_mismatch"},
            )
        expected_timecode = (
            f"{_format_timestamp(cue.start)} --> {_format_timestamp(cue.end)}"
        )
        if lines[1] != expected_timecode:
            raise _export_backend_error(
                ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE,
                "An SRT timecode does not match its frozen cue",
                ExportPhase.VERIFY,
                details={"reason": "caption_sidecar_roundtrip_mismatch"},
            )
        if "\n".join(lines[2:]) != cue.text:
            raise _export_backend_error(
                ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE,
                "SRT text does not match its frozen cue",
                ExportPhase.VERIFY,
                details={"reason": "caption_sidecar_roundtrip_mismatch"},
            )


def export_caption_sidecar(
    plan: CaptionSidecarPlan,
    *,
    cancelled: object | None = None,
) -> CaptionSidecarReceipt:
    """Publish one independent SRT file through the shared atomic boundary."""

    if not isinstance(plan, CaptionSidecarPlan):
        raise TypeError("plan must be a CaptionSidecarPlan")
    if cancelled is not None and not callable(cancelled):
        raise TypeError("cancelled must be callable or None")
    if cancelled is not None and cancelled():
        raise _export_backend_error(
            ExportBackendErrorCode.CANCELLED,
            "The SRT sidecar was cancelled",
            ExportPhase.RENDER,
            path=plan.target_path,
            details={"reason": "caption_sidecar_cancelled"},
        )
    text = format_srt_cues(plan.cues)
    _validate_written_text(text, plan.cues)
    target = Path(plan.target_path)
    temporary = target.parent / (
        f".{target.name}.movix-{plan.job_id}-{uuid4().hex}.tmp.srt"
    )
    try:
        data = text.encode("utf-8")
        with open(temporary, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if cancelled is not None and cancelled():
            raise _export_backend_error(
                ExportBackendErrorCode.CANCELLED,
                "The SRT sidecar was cancelled",
                ExportPhase.PUBLISH,
                path=plan.target_path,
                details={"reason": "caption_sidecar_cancelled"},
            )
        publication = publish_target(
            temporary,
            target,
            observation=plan.target_observation,
        )
    except ExportBackendError as error:
        failure = build_failure_report(target, temporary)
        raise ExportBackendError(
            code=error.code,
            message=error.message,
            phase=error.phase,
            path=error.path,
            entity_id=error.entity_id,
            details=error.details,
            diagnostics=error.diagnostics,
            publication=failure,
        ) from error
    except OSError as error:
        failure = build_failure_report(target, temporary)
        raise _export_backend_error(
            ExportBackendErrorCode.MUXER_WRITE_FAILED,
            "The SRT sidecar could not be written",
            ExportPhase.RENDER,
            path=plan.target_path,
            details={"reason": "caption_sidecar_write_failed"},
            publication=failure,
        ) from error
    return CaptionSidecarReceipt(
        job_id=plan.job_id,
        target_path=str(target.resolve()),
        track_id=plan.track_id,
        language=plan.language,
        cue_count=len(plan.cues),
        size_bytes=len(data),
        publication=publication,
    )


def observe_sidecar_target(target_path: str) -> LocalFileObservation:
    """Observe the exact sidecar target with the shared target observation."""

    return observe_local_file(target_path)
