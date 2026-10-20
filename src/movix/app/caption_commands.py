"""Caption command payloads and edit-request builders.

Owner: movix.app. One module builds the exact ProjectEditRequest for every
caption intent so the Workspace Command Router stays the only writer and every
operation keeps one transaction boundary. Identity (new Track/Cue ids) is
allocated here, never derived from text, order or pixels.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from movix.core import (
    CaptionCue,
    CaptionFont,
    CaptionLanguage,
    CaptionStyle,
    EntityId,
    Time,
    TimeRange,
)
from movix.core._project import Project
from movix.editing import (
    AddCaptionTrackEdit,
    InsertCaptionCuesEdit,
    MergeCaptionCuesEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    ProjectEditVersion,
    RemoveCaptionCuesEdit,
    RemoveCaptionTrackEdit,
    ReplaceCaptionFontEdit,
    SetCaptionCueEdit,
    SetCaptionLanguageEdit,
    SetCaptionStyleEdit,
    SetMainCaptionTrackEdit,
    SplitCaptionCueEdit,
)
from movix.core._local_file_observation import LocalFileObservation

from .caption_import import (
    CaptionImportCandidate,
    build_caption_import_request,
)

__all__ = (
    "AddCaptionTrackCommandPayload",
    "AddCaptionCueCommandPayload",
    "CaptionImportCommandPayload",
    "CaptionSidecarCommandPayload",
    "MergeCaptionCuesCommandPayload",
    "RemoveCaptionCuesCommandPayload",
    "RemoveCaptionTrackCommandPayload",
    "ReplaceCaptionFontCommandPayload",
    "SetCaptionCueCommandPayload",
    "SetCaptionLanguageCommandPayload",
    "SetCaptionStyleCommandPayload",
    "SetMainCaptionTrackCommandPayload",
    "SplitCaptionCueCommandPayload",
    "build_caption_track_request",
    "build_caption_cue_request",
    "validate_caption_import_binding",
)


def _uuid() -> str:
    return f"caption-{uuid4().hex}"


def _require_id(value: object, field: str) -> EntityId:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty EntityId")
    return value


@dataclass(frozen=True, slots=True)
class AddCaptionTrackCommandPayload:
    name: str
    language: CaptionLanguage
    style: CaptionStyle

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")
        if not isinstance(self.language, CaptionLanguage):
            raise TypeError("language must be a CaptionLanguage")
        if not isinstance(self.style, CaptionStyle):
            raise TypeError("style must be a CaptionStyle")


@dataclass(frozen=True, slots=True)
class RemoveCaptionTrackCommandPayload:
    track_id: EntityId
    main_caption_track_id: EntityId | None = None
    clears_main_caption_track: bool = False

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        if self.main_caption_track_id is not None:
            _require_id(self.main_caption_track_id, "main_caption_track_id")
        if not isinstance(self.clears_main_caption_track, bool):
            raise TypeError("clears_main_caption_track must be a boolean")


@dataclass(frozen=True, slots=True)
class SetMainCaptionTrackCommandPayload:
    track_id: EntityId | None

    def __post_init__(self) -> None:
        if self.track_id is not None:
            _require_id(self.track_id, "track_id")


@dataclass(frozen=True, slots=True)
class SetCaptionLanguageCommandPayload:
    track_id: EntityId
    language: CaptionLanguage

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        if not isinstance(self.language, CaptionLanguage):
            raise TypeError("language must be a CaptionLanguage")


@dataclass(frozen=True, slots=True)
class SetCaptionStyleCommandPayload:
    track_id: EntityId
    style: CaptionStyle

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        if not isinstance(self.style, CaptionStyle):
            raise TypeError("style must be a CaptionStyle")


@dataclass(frozen=True, slots=True)
class ReplaceCaptionFontCommandPayload:
    track_ids: tuple[EntityId, ...]
    font: CaptionFont

    def __post_init__(self) -> None:
        if not isinstance(self.track_ids, tuple) or not self.track_ids:
            raise ValueError("track_ids must be a non-empty tuple")
        for value in self.track_ids:
            _require_id(value, "track_ids")
        if not isinstance(self.font, CaptionFont):
            raise TypeError("font must be a CaptionFont")


@dataclass(frozen=True, slots=True)
class AddCaptionCueCommandPayload:
    track_id: EntityId
    text: str
    start: Time
    duration: Time

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        if not isinstance(self.text, str):
            raise TypeError("text must be a string")
        if not isinstance(self.start, Time) or not isinstance(self.duration, Time):
            raise TypeError("start and duration must be Time values")


@dataclass(frozen=True, slots=True)
class SetCaptionCueCommandPayload:
    track_id: EntityId
    cue_id: EntityId
    text: str
    start: Time
    duration: Time

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.cue_id, "cue_id")
        if not isinstance(self.text, str):
            raise TypeError("text must be a string")
        if not isinstance(self.start, Time) or not isinstance(self.duration, Time):
            raise TypeError("start and duration must be Time values")


@dataclass(frozen=True, slots=True)
class RemoveCaptionCuesCommandPayload:
    track_id: EntityId
    cue_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        if not isinstance(self.cue_ids, tuple) or not self.cue_ids:
            raise ValueError("cue_ids must be a non-empty tuple")
        for value in self.cue_ids:
            _require_id(value, "cue_ids")


@dataclass(frozen=True, slots=True)
class SplitCaptionCueCommandPayload:
    track_id: EntityId
    cue_id: EntityId
    at: Time
    left_text: str
    right_text: str

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.cue_id, "cue_id")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if not isinstance(self.left_text, str) or not isinstance(
            self.right_text, str
        ):
            raise TypeError("left_text and right_text must be strings")


@dataclass(frozen=True, slots=True)
class MergeCaptionCuesCommandPayload:
    track_id: EntityId
    first_cue_id: EntityId
    second_cue_id: EntityId
    text: str

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.first_cue_id, "first_cue_id")
        _require_id(self.second_cue_id, "second_cue_id")
        if self.first_cue_id == self.second_cue_id:
            raise ValueError("merge requires two distinct cue ids")
        if not isinstance(self.text, str):
            raise TypeError("text must be a string")


@dataclass(frozen=True, slots=True)
class CaptionImportCommandPayload:
    candidate: CaptionImportCandidate

    def __post_init__(self) -> None:
        if not isinstance(self.candidate, CaptionImportCandidate):
            raise TypeError("candidate must be a CaptionImportCandidate")


@dataclass(frozen=True, slots=True)
class CaptionSidecarCommandPayload:
    target_path: str
    observation: LocalFileObservation

    def __post_init__(self) -> None:
        if not isinstance(self.target_path, str) or not self.target_path:
            raise ValueError("target_path must be a non-empty string")
        if not isinstance(self.observation, LocalFileObservation):
            raise TypeError("observation must be a LocalFileObservation")


def _request(
    version: ProjectEditVersion,
    operation: ProjectEditOperation,
    name: str,
    impact: str,
) -> ProjectEditRequest:
    return ProjectEditRequest(
        expected=version,
        operations=(operation,),
        name=name,
        impact_summary=(impact,),
    )


def build_caption_track_request(
    version: ProjectEditVersion,
    payload: object,
) -> ProjectEditRequest | str:
    """Build the one edit request for a Track-level caption intent."""

    if isinstance(payload, AddCaptionTrackCommandPayload):
        return _request(
            version,
            AddCaptionTrackEdit(
                track_id=_uuid(),
                name=payload.name,
                language=payload.language,
                style=payload.style,
            ),
            "Add caption track",
            "caption_track",
        )
    if isinstance(payload, RemoveCaptionTrackCommandPayload):
        return _request(
            version,
            RemoveCaptionTrackEdit(
                track_id=payload.track_id,
                main_caption_track_id=payload.main_caption_track_id,
                clears_main_caption_track=payload.clears_main_caption_track,
            ),
            "Remove caption track",
            payload.track_id,
        )
    if isinstance(payload, SetMainCaptionTrackCommandPayload):
        return _request(
            version,
            SetMainCaptionTrackEdit(payload.track_id),
            "Set main caption track",
            payload.track_id or "caption_main_cleared",
        )
    if isinstance(payload, SetCaptionLanguageCommandPayload):
        return _request(
            version,
            SetCaptionLanguageEdit(payload.track_id, payload.language),
            "Set caption language",
            payload.track_id,
        )
    if isinstance(payload, SetCaptionStyleCommandPayload):
        return _request(
            version,
            SetCaptionStyleEdit(payload.track_id, payload.style),
            "Set caption style",
            payload.track_id,
        )
    if isinstance(payload, ReplaceCaptionFontCommandPayload):
        return _request(
            version,
            ReplaceCaptionFontEdit(payload.track_ids, payload.font),
            "Replace caption font",
            ",".join(payload.track_ids),
        )
    return "caption_command_payload_invalid"


def build_caption_cue_request(
    version: ProjectEditVersion,
    payload: object,
) -> ProjectEditRequest | str:
    """Build the one edit request for a cue-level caption intent."""

    if isinstance(payload, AddCaptionCueCommandPayload):
        if not payload.text.strip():
            return "caption_cue_text_empty"
        if payload.duration <= Time.zero():
            return "caption_cue_duration_invalid"
        cue = CaptionCue(
            _uuid(),
            payload.text,
            TimeRange(payload.start, payload.duration),
        )
        return _request(
            version,
            InsertCaptionCuesEdit(payload.track_id, (cue,)),
            "Add caption cue",
            cue.id,
        )
    if isinstance(payload, SetCaptionCueCommandPayload):
        if not payload.text.strip():
            return "caption_cue_text_empty"
        if payload.duration <= Time.zero():
            return "caption_cue_duration_invalid"
        cue = CaptionCue(
            payload.cue_id,
            payload.text,
            TimeRange(payload.start, payload.duration),
        )
        return _request(
            version,
            SetCaptionCueEdit(payload.track_id, cue),
            "Edit caption cue",
            cue.id,
        )
    if isinstance(payload, RemoveCaptionCuesCommandPayload):
        return _request(
            version,
            RemoveCaptionCuesEdit(payload.track_id, payload.cue_ids),
            "Remove caption cues",
            ",".join(payload.cue_ids),
        )
    if isinstance(payload, SplitCaptionCueCommandPayload):
        if not payload.left_text.strip() or not payload.right_text.strip():
            return "caption_split_text_empty"
        return _request(
            version,
            SplitCaptionCueEdit(
                track_id=payload.track_id,
                cue_id=payload.cue_id,
                at=payload.at,
                left_text=payload.left_text,
                right_text=payload.right_text,
                right_cue_id=_uuid(),
            ),
            "Split caption cue",
            payload.cue_id,
        )
    if isinstance(payload, MergeCaptionCuesCommandPayload):
        if not payload.text.strip():
            return "caption_merge_text_empty"
        return _request(
            version,
            MergeCaptionCuesEdit(
                track_id=payload.track_id,
                first_cue_id=payload.first_cue_id,
                second_cue_id=payload.second_cue_id,
                text=payload.text,
            ),
            "Merge caption cues",
            payload.first_cue_id,
        )
    return "caption_command_payload_invalid"


def validate_caption_import_binding(
    candidate: CaptionImportCandidate,
    project: Project,
    *,
    tab_id: EntityId,
    session_id: EntityId,
    runtime_id: EntityId,
    runtime_generation: int,
    current: ProjectEditVersion,
) -> str | None:
    """Return a stable rejection reason when a candidate may not commit."""

    request = candidate.request
    if request.tab_id != tab_id:
        return "caption_import_tab_stale"
    if request.runtime_id != runtime_id:
        return "caption_import_runtime_stale"
    if request.runtime_generation != runtime_generation:
        return "caption_import_runtime_stale"
    if request.version.session_id != session_id:
        return "caption_import_session_stale"
    if request.version != current:
        return "caption_import_project_stale"
    if request.version.project_id != project.id:
        return "caption_import_project_stale"
    if request.version.sequence_id != project.sequence.id:
        return "caption_import_project_stale"
    if request.target.track_id is not None:
        try:
            track = project.timeline.get_track(request.target.track_id)
        except Exception:
            return "caption_import_target_stale"
        if track.caption is None:
            return "caption_import_target_invalid"
    return None


def build_caption_import_edit_request(
    candidate: CaptionImportCandidate,
) -> ProjectEditRequest | str:
    return build_caption_import_request(candidate)
