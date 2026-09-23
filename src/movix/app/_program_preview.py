from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    LocalSemanticMediaTarget,
    Time,
    TimeRange,
)
from movix.program import (
    ProgramAudioSpan,
    ProgramEvaluationSuccess,
    ProgramFullSemantics,
    ProgramSegment,
    ProgramSourceDependency,
)
from movix.ui import PreviewRequest

from .preview_audio import (
    PreviewAudioResolution,
    PreviewAudioSilenceReason,
    ResolvedPreviewAudioContent,
    ResolvedPreviewAudioMix,
    ResolvedPreviewAudioSilence,
    ResolvedPreviewOutsideTimeline,
)


class _ProgramPreviewProjection:
    """Resolve decoder work solely from one admitted FULL Program value."""

    def __init__(self, program: ProgramEvaluationSuccess) -> None:
        if type(program) is not ProgramEvaluationSuccess:
            raise TypeError("program must be an exact ProgramEvaluationSuccess")
        if not isinstance(program.semantics, ProgramFullSemantics):
            raise ValueError("Preview requires FULL Program semantics")
        self._program = program
        self._semantics = program.semantics
        self._dependencies = {
            dependency.source: dependency
            for dependency in program.source_dependencies
        }

    @property
    def program(self) -> ProgramEvaluationSuccess:
        return self._program

    @property
    def project_id(self) -> str:
        return self._program.correlation.project_id

    @property
    def timeline_id(self) -> str:
        return self._program.correlation.graph_id

    @property
    def edit_rate(self) -> FrameRate:
        return self._semantics.header.edit_rate

    @property
    def duration(self) -> Time:
        return self._semantics.header.eos

    def has_future_audio(self, at: Time = Time.zero()) -> bool:
        return any(
            segment.timeline_range.end > at
            and segment.audio_contributions
            for segment in self._semantics.segments
        )

    def resolve_video_request(
        self,
        at: Time,
        *,
        generation: int,
    ) -> PreviewRequest | None:
        segment = self._segment_at(at)
        if segment is None or segment.video is None:
            return None
        video = segment.video
        dependency = self._dependency(video.source)
        target = dependency.semantic_media_target
        if not isinstance(target, LocalSemanticMediaTarget):
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Preview Program requires a Core-issued local media target",
                entity_id=video.source.asset_id,
            )
        source_time = video.source_range.start + (
            at - video.timeline_range.start
        )
        sample_time, source_frame = _resolve_video_sample(
            source_time,
            conform=video.conform,
            dependency=dependency,
            clip_id=video.clip_id,
        )
        if dependency.display_transform is None:
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Preview Program video dependency has no display transform",
                entity_id=video.source.asset_id,
            )
        return PreviewRequest(
            generation=generation,
            timeline_id=self.timeline_id,
            timeline_time=at,
            track_id=video.track_id,
            clip_id=video.clip_id,
            asset_id=video.source.asset_id,
            stream_id=video.source.stream_id,
            media_target=target,
            source_time=source_time,
            sample_time=sample_time,
            source_frame=source_frame,
            binding=dependency.binding,
            display_transform=dependency.display_transform,
            source_revision=self._program.correlation.project_revision,
        )

    def resolve_audio_at(self, at: Time) -> PreviewAudioResolution:
        segment = self._segment_at(at)
        if segment is None:
            return ResolvedPreviewOutsideTimeline(
                timeline_id=self.timeline_id,
                timeline_time=at,
                timeline_duration=self.duration,
            )
        remaining = TimeRange(at, segment.timeline_range.end - at)
        audio_contributions = segment.audio_contributions
        if not audio_contributions:
            return ResolvedPreviewAudioSilence(
                timeline_id=self.timeline_id,
                timeline_range=remaining,
                reason=PreviewAudioSilenceReason.CANONICAL_SILENCE,
            )
        contents = tuple(
            self._audio_content(audio, at, remaining)
            for audio in audio_contributions
        )
        if len(contents) == 1:
            return contents[0]
        return ResolvedPreviewAudioMix(
            timeline_id=self.timeline_id,
            timeline_range=remaining,
            contributions=contents,
        )

    def _audio_content(
        self,
        audio: ProgramAudioSpan,
        at: Time,
        remaining: TimeRange,
    ) -> ResolvedPreviewAudioContent:
        if not isinstance(audio, ProgramAudioSpan):
            raise TypeError("Preview Program audio contribution has an unsupported value")
        dependency = self._dependency(audio.source)
        target = dependency.semantic_media_target
        if not isinstance(target, LocalSemanticMediaTarget):
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Preview Program requires a Core-issued local audio target",
                entity_id=audio.source.asset_id,
            )
        source_start = audio.source_range.start + (
            at - audio.timeline_range.start
        )
        source_range = TimeRange(source_start, remaining.duration)
        if dependency.declared_sample_rate is None:
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Preview audio requires an approved source sample rate",
                entity_id=audio.source.asset_id,
            )
        return ResolvedPreviewAudioContent(
            timeline_id=self.timeline_id,
            timeline_range=remaining,
            track_id=audio.track_id,
            clip_id=audio.clip_id,
            asset_id=audio.source.asset_id,
            stream_id=audio.source.stream_id,
            media_target=target,
            source_range=source_range,
            asset_presentation_range=TimeRange(
                dependency.presentation_offset + source_start,
                remaining.duration,
            ),
            source_sample_rate=dependency.declared_sample_rate,
            binding=dependency.binding,
            physical_first_presentation_time=dependency.presentation_offset,
        )

    def _segment_at(self, at: Time) -> ProgramSegment | None:
        if not isinstance(at, Time) or at < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Preview Program time must be a non-negative Time",
                path="at",
                details={"at": repr(at)},
            )
        if at >= self.duration:
            return None
        for segment in self._semantics.segments:
            if segment.timeline_range.contains(at):
                return segment
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Preview Program segment partition does not cover an in-range time",
            entity_id=self.timeline_id,
        )

    def _dependency(self, source: object) -> ProgramSourceDependency:
        try:
            return self._dependencies[source]
        except KeyError as error:
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Preview Program source dependency is missing",
                entity_id=getattr(source, "asset_id", None),
            ) from error


def _resolve_video_sample(
    source_time: Time,
    *,
    conform: ConformPolicy,
    dependency: ProgramSourceDependency,
    clip_id: str,
) -> tuple[Time, int | None]:
    frame_rate = dependency.frame_rate
    if conform is ConformPolicy.NONE:
        if frame_rate is None:
            return source_time, None
        position = source_time.to_fraction() * _rate_fraction(frame_rate)
        if position.denominator != 1:
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "conform=none Program source time must align to frame_rate",
                entity_id=clip_id,
            )
        return source_time, position.numerator
    if conform is not ConformPolicy.NEAREST_FRAME or frame_rate is None:
        raise CoreError(
            ErrorCode.UNSUPPORTED_CONFORM,
            "Preview Program nearest_frame requires a known frame_rate",
            entity_id=clip_id,
        )
    position = source_time.to_fraction() * _rate_fraction(frame_rate)
    earlier = position.numerator // position.denominator
    remainder = position.numerator % position.denominator
    source_frame = (
        earlier if remainder * 2 <= position.denominator else earlier + 1
    )
    if dependency.declared_duration is not None:
        end_position = (
            dependency.declared_duration.to_fraction()
            * _rate_fraction(frame_rate)
        )
        last_frame = -(-end_position.numerator // end_position.denominator) - 1
        source_frame = min(source_frame, last_frame)
    return Time.frames(source_frame, frame_rate), source_frame


def _rate_fraction(frame_rate: FrameRate) -> Fraction:
    return Fraction(frame_rate.numerator, frame_rate.denominator)


__all__: list[str] = []
