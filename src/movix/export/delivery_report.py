"""Full delivery report: frozen inputs, capabilities and per-file results.

Owner: ``movix.export``. A report is a task result, never Project truth: it
does not enter Project JSON, history, the save baseline, dirty or recovery. The
user saves it explicitly; deleting recent summaries never deletes a saved
report. Encoding is strict and versioned so a later reader cannot silently
accept an unknown shape.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from .delivery import (
    DELIVERY_REPORT_VERSION,
    DeliveryFrozenRequest,
    DeliveryMediaRequirement,
    DeliverySettings,
    DeliveryTargetLayout,
    _encode_settings,
)
from .report import ExportArtifact, ExportPublicationReport

if TYPE_CHECKING:  # pragma: no cover - typing only, no runtime import cycle
    from .delivery_tasks import (
        DeliveryTargetResult,
        DeliveryTask,
        DeliveryTaskState,
    )


@dataclass(frozen=True, slots=True)
class DeliveryReportTarget:
    kind: str
    path: str
    state: str
    size_bytes: int | None = None
    error_code: str | None = None
    error_details: tuple[tuple[str, str], ...] = ()
    target_preserved: bool = True
    temporary_cleaned: bool = True
    cleanup_failures: tuple[str, ...] = ()
    open_error_code: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("kind", "path", "state"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty string")
        if self.size_bytes is not None and (
            isinstance(self.size_bytes, bool)
            or not isinstance(self.size_bytes, int)
            or self.size_bytes < 0
        ):
            raise ValueError("size_bytes must be a non-negative int or None")
        pairs = tuple(tuple(pair) for pair in self.error_details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in pairs
        ):
            raise TypeError("error_details must contain string pairs")
        object.__setattr__(self, "error_details", tuple(sorted(pairs)))
        for field_name in ("target_preserved", "temporary_cleaned"):
            if not isinstance(getattr(self, field_name), bool):
                raise TypeError(f"{field_name} must be bool")
        failures = tuple(self.cleanup_failures)
        if any(not isinstance(item, str) or not item for item in failures):
            raise ValueError(
                "cleanup_failures must contain non-empty paths"
            )
        object.__setattr__(self, "cleanup_failures", failures)


@dataclass(frozen=True, slots=True)
class DeliveryReport:
    """One complete, user-saved delivery receipt."""

    report_version: str
    task_id: str
    task_state: str
    created_at_ms: int
    finished_at_ms: int | None
    project_id: str
    sequence_id: str
    timeline_id: str
    project_name: str
    project_path: str | None
    project_dirty: bool
    project_revision: int
    purpose: str
    preset_id: str
    preset_name: str
    settings: DeliverySettings
    range_scope: str
    range_start_frame: int
    range_end_frame: int
    range_duration_frames: int
    program_end_time: str
    canvas_width: int
    canvas_height: int
    canvas_par: str
    edit_rate: str
    video_layer_count: int
    audio_contribution_count: int
    effect_count: int
    color_grade_count: int
    lut_count: int
    transition_group_count: int
    graphics_layer_count: int
    caption_layer_count: int
    caption_policy: str
    caption_track_id: str | None
    caption_language: str | None
    caption_cue_count: int
    provider_id: str
    profile_id: str
    media_requirements: tuple[DeliveryMediaRequirement, ...]
    targets: tuple[DeliveryReportTarget, ...]
    error_code: str | None
    error_message: str | None
    error_phase: str | None
    stale_reason: str | None
    task_phases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.report_version != DELIVERY_REPORT_VERSION:
            raise ValueError("DeliveryReport report_version is not supported")
        for field_name in (
            "task_id",
            "task_state",
            "project_id",
            "sequence_id",
            "timeline_id",
            "project_name",
            "purpose",
            "preset_id",
            "preset_name",
            "range_scope",
            "program_end_time",
            "canvas_par",
            "edit_rate",
            "caption_policy",
            "provider_id",
            "profile_id",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty string")
        if not isinstance(self.settings, DeliverySettings):
            raise TypeError("settings must be DeliverySettings")
        for field_name in (
            "created_at_ms",
            "project_revision",
            "range_start_frame",
            "range_end_frame",
            "range_duration_frames",
            "canvas_width",
            "canvas_height",
            "video_layer_count",
            "audio_contribution_count",
            "effect_count",
            "color_grade_count",
            "lut_count",
            "transition_group_count",
            "graphics_layer_count",
            "caption_layer_count",
            "caption_cue_count",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative int")
        if not isinstance(self.project_dirty, bool):
            raise TypeError("project_dirty must be bool")
        media = tuple(self.media_requirements)
        if any(not isinstance(item, DeliveryMediaRequirement) for item in media):
            raise TypeError(
                "media_requirements must contain DeliveryMediaRequirement values"
            )
        object.__setattr__(self, "media_requirements", media)
        targets = tuple(self.targets)
        if not targets or any(
            not isinstance(item, DeliveryReportTarget) for item in targets
        ):
            raise TypeError(
                "targets must contain DeliveryReportTarget values"
            )
        object.__setattr__(self, "targets", targets)
        phases = tuple(self.task_phases)
        if any(not isinstance(item, str) or not item for item in phases):
            raise ValueError(
                "task_phases must contain non-empty state tokens"
            )
        object.__setattr__(self, "task_phases", phases)

    @property
    def cleanup_failures(self) -> tuple[str, ...]:
        return tuple(
            path
            for target in self.targets
            for path in target.cleanup_failures
        )


def _frame_index(value: object, edit_rate: object) -> int:
    from fractions import Fraction

    position = value.to_fraction() * Fraction(  # type: ignore[attr-defined]
        edit_rate.numerator,  # type: ignore[attr-defined]
        edit_rate.denominator,  # type: ignore[attr-defined]
    )
    return -(-position.numerator // position.denominator)


def _report_target(
    result: "DeliveryTargetResult",
) -> DeliveryReportTarget:
    publication: ExportPublicationReport | None = result.publication
    artifacts: tuple[ExportArtifact, ...] = (
        () if publication is None else publication.artifacts
    )
    return DeliveryReportTarget(
        kind=result.kind.value,
        path=result.path,
        state=result.state.value,
        size_bytes=result.size_bytes,
        error_code=result.error_code,
        error_details=result.error_details,
        target_preserved=(
            True if publication is None else publication.target_preserved
        ),
        temporary_cleaned=(
            True if publication is None else publication.temporary_cleaned
        ),
        cleanup_failures=tuple(
            artifact.path for artifact in artifacts if not artifact.cleaned
        ),
        open_error_code=result.open_error_code,
    )


def build_delivery_report(
    task: "DeliveryTask",
    *,
    provider_id: str,
    profile_id: str,
) -> DeliveryReport:
    """Freeze one task's full receipt from its own typed facts."""

    request: DeliveryFrozenRequest = task.request
    summary = request.summary
    edit_rate = summary.edit_rate
    for field_name, value in (
        ("provider_id", provider_id),
        ("profile_id", profile_id),
    ):
        if not isinstance(value, str) or not value:
            raise ValueError(f"{field_name} must be a non-empty string")
    return DeliveryReport(
        report_version=DELIVERY_REPORT_VERSION,
        task_id=task.task_id,
        task_state=task.state.value,
        created_at_ms=task.created_at_ms,
        finished_at_ms=task.finished_at_ms,
        project_id=request.project_id,
        sequence_id=request.sequence_id,
        timeline_id=request.timeline_id,
        project_name=request.project_name,
        project_path=request.project_path,
        project_dirty=request.project_dirty,
        project_revision=request.project_revision,
        purpose=request.purpose.value,
        preset_id=request.preset_id,
        preset_name=request.preset_name,
        settings=request.settings,
        range_scope=(
            "full"
            if request.requested_range.start.to_fraction() == 0
            and request.requested_range.end == summary.program_end
            else "explicit"
        ),
        range_start_frame=_frame_index(request.requested_range.start, edit_rate),
        range_end_frame=_frame_index(request.requested_range.end, edit_rate),
        range_duration_frames=_frame_index(
            request.requested_range.duration,
            edit_rate,
        ),
        program_end_time=str(summary.program_end),
        canvas_width=summary.canvas.width_pixels,
        canvas_height=summary.canvas.height_pixels,
        canvas_par=(
            f"{summary.canvas.pixel_aspect_ratio.numerator}/"
            f"{summary.canvas.pixel_aspect_ratio.denominator}"
        ),
        edit_rate=f"{edit_rate.numerator}/{edit_rate.denominator}",
        video_layer_count=summary.video_layer_count,
        audio_contribution_count=summary.audio_contribution_count,
        effect_count=summary.effect_count,
        color_grade_count=summary.color_grade_count,
        lut_count=summary.lut_count,
        transition_group_count=summary.transition_group_count,
        graphics_layer_count=summary.graphics_layer_count,
        caption_layer_count=summary.caption_layer_count,
        caption_policy=request.settings.captions.value,
        caption_track_id=request.caption_track_id,
        caption_language=(
            None
            if request.caption_language is None
            else request.caption_language.tag
        ),
        caption_cue_count=len(request.caption_cues),
        provider_id=provider_id,
        profile_id=profile_id,
        media_requirements=request.media_requirements,
        targets=tuple(_report_target(item) for item in task.targets),
        error_code=task.error_code,
        error_message=task.error_message,
        error_phase=task.error_phase,
        stale_reason=task.stale_reason,
        task_phases=task.phases,
    )


def encode_delivery_report(report: DeliveryReport) -> str:
    """Encode one report as strict, versioned, sorted JSON."""

    if not isinstance(report, DeliveryReport):
        raise TypeError("report must be a DeliveryReport")
    payload = {
        "version": report.report_version,
        "saved_at_utc": datetime.now(timezone.utc).isoformat(),
        "task": {
            "task_id": report.task_id,
            "state": report.task_state,
            "phases": list(report.task_phases),
            "created_at_ms": report.created_at_ms,
            "finished_at_ms": report.finished_at_ms,
            "error_code": report.error_code,
            "error_message": report.error_message,
            "error_phase": report.error_phase,
            "stale_reason": report.stale_reason,
        },
        "project": {
            "project_id": report.project_id,
            "sequence_id": report.sequence_id,
            "timeline_id": report.timeline_id,
            "name": report.project_name,
            "path": report.project_path,
            "dirty": report.project_dirty,
            "revision": report.project_revision,
            "canvas_width": report.canvas_width,
            "canvas_height": report.canvas_height,
            "canvas_par": report.canvas_par,
            "edit_rate": report.edit_rate,
            "program_end": report.program_end_time,
        },
        "delivery": {
            "purpose": report.purpose,
            "preset_id": report.preset_id,
            "preset_name": report.preset_name,
            "settings": _encode_settings(report.settings),
            "range_scope": report.range_scope,
            "range_start_frame": report.range_start_frame,
            "range_end_frame": report.range_end_frame,
            "range_duration_frames": report.range_duration_frames,
        },
        "program": {
            "video_layers": report.video_layer_count,
            "audio_contributions": report.audio_contribution_count,
            "effects": report.effect_count,
            "color_grades": report.color_grade_count,
            "creative_luts": report.lut_count,
            "transition_groups": report.transition_group_count,
            "graphics_layers": report.graphics_layer_count,
            "caption_layers": report.caption_layer_count,
        },
        "captions": {
            "policy": report.caption_policy,
            "track_id": report.caption_track_id,
            "language": report.caption_language,
            "cue_count": report.caption_cue_count,
        },
        "capability": {
            "provider_id": report.provider_id,
            "profile_id": report.profile_id,
        },
        "media": [
            {
                "asset_id": item.asset_id,
                "stream_id": item.stream_id,
                "kind": item.kind.value,
                "path": item.path,
            }
            for item in report.media_requirements
        ],
        "targets": [
            {
                "kind": item.kind,
                "path": item.path,
                "state": item.state,
                "size_bytes": item.size_bytes,
                "error_code": item.error_code,
                "error_details": dict(item.error_details),
                "target_preserved": item.target_preserved,
                "temporary_cleaned": item.temporary_cleaned,
                "cleanup_failures": list(item.cleanup_failures),
                "open_error_code": item.open_error_code,
            }
            for item in report.targets
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


def write_delivery_report(
    path: Path | str,
    report: DeliveryReport,
) -> Path:
    """Atomically write the user-saved report next to its chosen path."""

    target = Path(path)
    if target.suffix.lower() != ".json":
        raise ValueError("A saved delivery report must use the .json suffix")
    if not target.is_absolute():
        raise ValueError("A saved delivery report path must be absolute")
    text = encode_delivery_report(report)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        with open(temporary, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    except OSError:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return target


def report_target_layout(report: DeliveryReport) -> DeliveryTargetLayout:
    """Return the root/name a saved report's video target used."""

    for item in report.targets:
        if item.kind == "video":
            video = Path(item.path)
            return DeliveryTargetLayout(str(video.parent), video.stem)
    raise ValueError("DeliveryReport has no video target")


__all__ = [
    "DeliveryReport",
    "DeliveryReportTarget",
    "build_delivery_report",
    "encode_delivery_report",
    "report_target_layout",
    "write_delivery_report",
]
