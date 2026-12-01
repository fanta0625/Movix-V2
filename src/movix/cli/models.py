"""Typed request and result values of the headless Movix operations.

Every value here is immutable and framework-free. The CLI renders them as one
UTF-8 JSON document and the MCP server returns the same payload inside one tool
result, so both surfaces publish exactly one contract.

Frame numbers are always *Sequence edit-rate* frames unless a field name says
``source_`` (media position) or ``clip_`` (Clip-local position). The operation
contract keeps those three time bases explicit and never accepts a bare
"seconds" value that could be confused with another base.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import TypeAlias


# --------------------------------------------------------------------------
# edit operations
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SplitClipOperation:
    """Split one Clip at an internal Timeline frame."""

    clip_id: str
    timeline_frame: int

    kind = "split_clip"

    def __post_init__(self) -> None:
        _require_identity(self.clip_id, "clip_id")
        _require_frame(self.timeline_frame, "timeline_frame", positive=True)


@dataclass(frozen=True, slots=True)
class TrimClipOperation:
    """Trim one Clip edge to an absolute Timeline frame.

    ``timeline_start_frame`` and ``timeline_end_frame`` are Timeline instants,
    not source positions and not deltas.
    """

    clip_id: str
    timeline_start_frame: int | None = None
    timeline_end_frame: int | None = None

    kind = "trim_clip"

    def __post_init__(self) -> None:
        _require_identity(self.clip_id, "clip_id")
        if self.timeline_start_frame is None and self.timeline_end_frame is None:
            raise ValueError(
                "trim_clip requires timeline_start_frame or timeline_end_frame"
            )
        for name in ("timeline_start_frame", "timeline_end_frame"):
            value = getattr(self, name)
            if value is not None:
                _require_frame(value, name)


@dataclass(frozen=True, slots=True)
class MoveClipOperation:
    """Move one Clip to an absolute Timeline frame on a target Track."""

    clip_id: str
    track_id: str
    timeline_frame: int

    kind = "move_clip"

    def __post_init__(self) -> None:
        _require_identity(self.clip_id, "clip_id")
        _require_identity(self.track_id, "track_id")
        _require_frame(self.timeline_frame, "timeline_frame")


@dataclass(frozen=True, slots=True)
class AddCrossDissolveOperation:
    """Add one centered Cross Dissolve across an existing adjacent video cut."""

    left_clip_id: str
    right_clip_id: str
    duration_frames: int
    alignment: str = "center"
    offset_frames: int = 0

    kind = "add_cross_dissolve"

    def __post_init__(self) -> None:
        _require_identity(self.left_clip_id, "left_clip_id")
        _require_identity(self.right_clip_id, "right_clip_id")
        if self.left_clip_id == self.right_clip_id:
            raise ValueError("left_clip_id and right_clip_id must differ")
        _require_frame(self.duration_frames, "duration_frames", positive=True)
        if self.alignment not in {"center", "before_cut", "after_cut"}:
            raise ValueError(
                "alignment must be 'center', 'before_cut' or 'after_cut'"
            )
        if isinstance(self.offset_frames, bool) or not isinstance(
            self.offset_frames, int
        ):
            raise TypeError("offset_frames must be an integer")


@dataclass(frozen=True, slots=True)
class AddClipEffectOperation:
    """Append one blur entry to a Clip effect stack.

    ``radius`` is the blur radius in source display pixels, exactly the value
    ``movix.core.BlurEffectParams`` owns. ``active_start_frame`` and
    ``active_end_frame`` are Clip-local frames: ``None`` means the effect is
    active for the whole Clip, and both must be given together.
    """

    clip_id: str
    radius: Fraction
    active_start_frame: int | None = None
    active_end_frame: int | None = None

    kind = "add_clip_effect"

    def __post_init__(self) -> None:
        _require_identity(self.clip_id, "clip_id")
        if not isinstance(self.radius, Fraction):
            raise TypeError("radius must be an exact Fraction")
        if self.radius < 0:
            raise ValueError("radius must be non-negative")
        if (self.active_start_frame is None) != (self.active_end_frame is None):
            raise ValueError(
                "active_start_frame and active_end_frame must be given together"
            )
        for name in ("active_start_frame", "active_end_frame"):
            value = getattr(self, name)
            if value is not None:
                _require_frame(value, name)


EditOperation: TypeAlias = (
    SplitClipOperation
    | TrimClipOperation
    | MoveClipOperation
    | AddCrossDissolveOperation
    | AddClipEffectOperation
)

EDIT_OPERATION_KINDS: tuple[str, ...] = (
    "split_clip",
    "trim_clip",
    "move_clip",
    "add_cross_dissolve",
    "add_clip_effect",
)


# --------------------------------------------------------------------------
# requests
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InspectRequest:
    project: Path


@dataclass(frozen=True, slots=True)
class ValidateRequest:
    project: Path
    check_media: bool = True
    export_target: Path | None = None


@dataclass(frozen=True, slots=True)
class EditRequest:
    """One ordered batch, committed as a single transaction, then saved."""

    project: Path
    output: Path
    operations: tuple[EditOperation, ...] = ()
    replace_existing: bool = False


@dataclass(frozen=True, slots=True)
class PreviewFrameRequest:
    project: Path
    timeline_frame: int
    output: Path
    replace_existing: bool = False


@dataclass(frozen=True, slots=True)
class ExportRequest:
    project: Path
    output: Path
    start_frame: int | None = None
    end_frame: int | None = None
    replace_existing: bool = False
    timeout_seconds: float = 900.0


# --------------------------------------------------------------------------
# results
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ElementView:
    element_id: str
    kind: str
    asset_id: str
    stream_id: str
    source_start_frame: int
    source_duration_frames: int
    clip_start_frame: int
    clip_duration_frames: int

    def to_json(self) -> dict[str, object]:
        return {
            "element_id": self.element_id,
            "kind": self.kind,
            "asset_id": self.asset_id,
            "stream_id": self.stream_id,
            "source_start_frame": self.source_start_frame,
            "source_duration_frames": self.source_duration_frames,
            "clip_start_frame": self.clip_start_frame,
            "clip_duration_frames": self.clip_duration_frames,
        }


@dataclass(frozen=True, slots=True)
class EffectView:
    effect_id: str
    kind: str
    enabled: bool
    active_range: tuple[int, int] | None
    params: dict[str, object] = field(default_factory=dict)

    def to_json(self) -> dict[str, object]:
        return {
            "effect_id": self.effect_id,
            "kind": self.kind,
            "enabled": self.enabled,
            "active_range_clip_frames": (
                None if self.active_range is None else list(self.active_range)
            ),
            "params": dict(self.params),
        }


@dataclass(frozen=True, slots=True)
class ClipView:
    clip_id: str
    track_id: str
    name: str
    timeline_start_frame: int
    timeline_duration_frames: int
    elements: tuple[ElementView, ...] = ()
    effects: tuple[EffectView, ...] = ()
    transition_ids: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "clip_id": self.clip_id,
            "track_id": self.track_id,
            "name": self.name,
            "timeline_start_frame": self.timeline_start_frame,
            "timeline_duration_frames": self.timeline_duration_frames,
            "timeline_end_frame": (
                self.timeline_start_frame + self.timeline_duration_frames
            ),
            "elements": [element.to_json() for element in self.elements],
            "effects": [effect.to_json() for effect in self.effects],
            "transition_ids": list(self.transition_ids),
        }


@dataclass(frozen=True, slots=True)
class TrackView:
    track_id: str
    name: str
    kind: str
    locked: bool
    sync_locked: bool
    muted: bool
    solo: bool
    clips: tuple[ClipView, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "track_id": self.track_id,
            "name": self.name,
            "kind": self.kind,
            "locked": self.locked,
            "sync_locked": self.sync_locked,
            "muted": self.muted,
            "solo": self.solo,
            "clips": [clip.to_json() for clip in self.clips],
        }


@dataclass(frozen=True, slots=True)
class TransitionView:
    transition_id: str
    kind: str
    track_id: str
    left_clip_id: str
    right_clip_id: str | None
    duration_frames: int
    timeline_start_frame: int
    program_start_frame: int

    def to_json(self) -> dict[str, object]:
        return {
            "transition_id": self.transition_id,
            "kind": self.kind,
            "track_id": self.track_id,
            "left_clip_id": self.left_clip_id,
            "right_clip_id": self.right_clip_id,
            "duration_frames": self.duration_frames,
            "timeline_start_frame": self.timeline_start_frame,
            "program_start_frame": self.program_start_frame,
        }


@dataclass(frozen=True, slots=True)
class InspectResult:
    project_id: str
    project_name: str
    project_path: str
    sequence_id: str
    timeline_id: str
    edit_rate_numerator: int
    edit_rate_denominator: int
    canvas_width: int
    canvas_height: int
    duration_frames: int
    tracks: tuple[TrackView, ...]
    transitions: tuple[TransitionView, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "project": {
                "project_id": self.project_id,
                "name": self.project_name,
                "path": self.project_path,
                "sequence_id": self.sequence_id,
                "timeline_id": self.timeline_id,
                "edit_rate": {
                    "numerator": self.edit_rate_numerator,
                    "denominator": self.edit_rate_denominator,
                },
                "canvas": {
                    "width": self.canvas_width,
                    "height": self.canvas_height,
                },
                "duration_frames": self.duration_frames,
            },
            "tracks": [track.to_json() for track in self.tracks],
            "transitions": [
                transition.to_json() for transition in self.transitions
            ],
        }


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    code: str
    message: str
    subject: str | None = None

    def to_json(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "code": self.code,
            "message": self.message,
        }
        if self.subject is not None:
            payload["subject"] = self.subject
        return payload


@dataclass(frozen=True, slots=True)
class ValidateResult:
    project_id: str
    structural: tuple[ValidationIssue, ...] = ()
    media: tuple[ValidationIssue, ...] = ()
    export_target: tuple[ValidationIssue, ...] = ()

    @property
    def ok(self) -> bool:
        return not (self.structural or self.media or self.export_target)

    def to_json(self) -> dict[str, object]:
        return {
            "project_id": self.project_id,
            "ok": self.ok,
            "structural": [issue.to_json() for issue in self.structural],
            "media": [issue.to_json() for issue in self.media],
            "export_target": [
                issue.to_json() for issue in self.export_target
            ],
        }


@dataclass(frozen=True, slots=True)
class EditResult:
    output_path: str
    replaced_existing: bool
    applied_operations: tuple[str, ...]
    project_id: str
    project_revision: int
    history_entry: str
    clip_ids: tuple[str, ...] = ()
    transition_ids: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "output_path": self.output_path,
            "replaced_existing": self.replaced_existing,
            "applied_operations": list(self.applied_operations),
            "project_id": self.project_id,
            "project_revision": self.project_revision,
            "history_entry": self.history_entry,
            "clip_ids": list(self.clip_ids),
            "transition_ids": list(self.transition_ids),
        }


@dataclass(frozen=True, slots=True)
class PreviewFrameResult:
    output_path: str
    timeline_frame: int
    width: int
    height: int
    video_layer_count: int
    has_caption: bool
    has_graphics: bool
    replaced_existing: bool

    def to_json(self) -> dict[str, object]:
        return {
            "output_path": self.output_path,
            "timeline_frame": self.timeline_frame,
            "width": self.width,
            "height": self.height,
            "video_layer_count": self.video_layer_count,
            "has_caption": self.has_caption,
            "has_graphics": self.has_graphics,
            "replaced_existing": self.replaced_existing,
        }


@dataclass(frozen=True, slots=True)
class ExportResult:
    output_path: str
    video_frame_count: int
    replaced_existing: bool

    def to_json(self) -> dict[str, object]:
        return {
            "output_path": self.output_path,
            "video_frame_count": self.video_frame_count,
            "replaced_existing": self.replaced_existing,
        }


def _require_identity(value: object, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty identity string")


def _require_frame(value: object, field_name: str, *, positive: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an integer frame number")
    if value < 0 or (positive and value == 0):
        raise ValueError(f"{field_name} is outside the supported range")


__all__ = (
    "AddClipEffectOperation",
    "AddCrossDissolveOperation",
    "ClipView",
    "EDIT_OPERATION_KINDS",
    "EditOperation",
    "EditRequest",
    "EditResult",
    "EffectView",
    "ElementView",
    "ExportRequest",
    "ExportResult",
    "InspectRequest",
    "InspectResult",
    "MoveClipOperation",
    "PreviewFrameRequest",
    "PreviewFrameResult",
    "SplitClipOperation",
    "TrackView",
    "TransitionView",
    "TrimClipOperation",
    "ValidateRequest",
    "ValidateResult",
    "ValidationIssue",
)
