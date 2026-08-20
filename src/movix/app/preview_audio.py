from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

from movix.core import (
    ContainerStreamBinding,
    EntityId,
    LocalSemanticMediaTarget,
    Time,
    TimeRange,
)
from movix.program import ProgramEvaluationSuccess


class PreviewAudioSilenceReason(str, Enum):
    CANONICAL_SILENCE = "canonical_silence"


@dataclass(frozen=True, slots=True)
class ResolvedPreviewAudioContent:
    timeline_id: EntityId
    timeline_range: TimeRange
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    media_target: LocalSemanticMediaTarget
    source_range: TimeRange
    asset_presentation_range: TimeRange
    source_sample_rate: int | None
    binding: ContainerStreamBinding | None
    physical_first_presentation_time: Time


@dataclass(frozen=True, slots=True)
class ResolvedPreviewAudioSilence:
    timeline_id: EntityId
    timeline_range: TimeRange
    reason: PreviewAudioSilenceReason


@dataclass(frozen=True, slots=True)
class ResolvedPreviewOutsideTimeline:
    timeline_id: EntityId
    timeline_time: Time
    timeline_duration: Time


PreviewAudioResolution: TypeAlias = (
    ResolvedPreviewAudioContent
    | ResolvedPreviewAudioSilence
    | ResolvedPreviewOutsideTimeline
)


def resolve_preview_audio_at(
    program: ProgramEvaluationSuccess,
    at: Time,
) -> PreviewAudioResolution:
    """Resolve audio solely from one admitted FULL Program."""
    from ._program_preview import _ProgramPreviewProjection

    return _ProgramPreviewProjection(program).resolve_audio_at(at)


def has_future_preview_audio(
    program: ProgramEvaluationSuccess,
    at: Time = Time.zero(),
) -> bool:
    """Return whether an admitted FULL Program has audio after ``at``."""
    from ._program_preview import _ProgramPreviewProjection

    return _ProgramPreviewProjection(program).has_future_audio(at)


__all__ = [
    "PreviewAudioResolution",
    "PreviewAudioSilenceReason",
    "ResolvedPreviewAudioContent",
    "ResolvedPreviewAudioSilence",
    "ResolvedPreviewOutsideTimeline",
    "has_future_preview_audio",
    "resolve_preview_audio_at",
]
