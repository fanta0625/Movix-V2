from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import TypeAlias

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    CoreError,
    EntityId,
    ErrorCode,
    FrameRate,
    MediaClip,
    Project,
    ResolvedVideoContent,
    ResolvedVideoGap,
    Time,
    TimeRange,
    Timeline,
    Track,
    TrackKind,
    VideoStream,
    resolve_video_at,
)


class PreviewAudioSilenceReason(str, Enum):
    VIDEO_GAP = "video_gap"
    VISIBLE_VIDEO_UNLINKED = "visible_video_unlinked"
    VIDEO_ONLY_ASSET = "video_only_asset"


@dataclass(frozen=True, slots=True)
class ResolvedPreviewAudioContent:
    timeline_id: EntityId
    timeline_range: TimeRange
    link_id: EntityId
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    linked_video_stream_id: EntityId
    uri: str
    source_range: TimeRange
    asset_presentation_range: TimeRange
    declared_sample_rate: int | None
    binding: ContainerStreamBinding | None
    linked_video_binding: ContainerStreamBinding | None
    presentation_offset: Time
    linked_video_presentation_offset: Time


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
    project: Project,
    timeline_id: EntityId,
    at: Time,
) -> PreviewAudioResolution:
    """Resolve the visible video's linked original audio without media I/O."""
    if not isinstance(project, Project):
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "project must be a Project",
            details={"project_type": type(project).__name__},
        )

    timeline = project.get_timeline(timeline_id)
    if not isinstance(at, Time) or at < Time.zero():
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Preview audio time must be a non-negative Time",
            entity_id=timeline.id,
            path="at",
            details={"at": repr(at)},
        )

    if at >= timeline.duration:
        return ResolvedPreviewOutsideTimeline(
            timeline_id=timeline.id,
            timeline_time=at,
            timeline_duration=timeline.duration,
        )

    video_time = _floor_to_edit_rate(
        at, project.sequence.program_settings.edit_rate
    )
    video_resolution = resolve_video_at(project, timeline.id, video_time)

    if isinstance(video_resolution, ResolvedVideoGap):
        return ResolvedPreviewAudioSilence(
            timeline_id=timeline.id,
            timeline_range=TimeRange(
                at,
                _next_visual_boundary(
                    project,
                    timeline,
                    at=at,
                    visible_clip_id=None,
                )
                - at,
            ),
            reason=PreviewAudioSilenceReason.VIDEO_GAP,
        )
    if not isinstance(video_resolution, ResolvedVideoContent):
        raise AssertionError("In-range preview audio resolution must be content or gap")

    visible = video_resolution.visible
    visible_clip = timeline.get_item(visible.clip_id)
    if not isinstance(visible_clip, MediaClip):
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Visible video item must be a MediaClip",
            entity_id=visible.clip_id,
        )
    visible_asset = project.get_asset(visible.asset_id)
    visible_stream = visible_asset.get_stream(visible.stream_id)
    if not isinstance(visible_stream, VideoStream):
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Visible video Clip must reference a VideoStream",
            entity_id=visible.clip_id,
        )

    segment_end = _next_visual_boundary(
        project,
        timeline,
        at=at,
        visible_clip_id=visible.clip_id,
    )
    segment_range = TimeRange(at, segment_end - at)
    link = timeline.find_av_clip_link_for_clip(visible.clip_id)
    if link is None:
        reason = (
            PreviewAudioSilenceReason.VISIBLE_VIDEO_UNLINKED
            if any(isinstance(stream, AudioStream) for stream in visible_asset.streams)
            else PreviewAudioSilenceReason.VIDEO_ONLY_ASSET
        )
        return ResolvedPreviewAudioSilence(
            timeline_id=timeline.id,
            timeline_range=segment_range,
            reason=reason,
        )

    audio_track, audio_clip = _find_media_clip(timeline, link.audio_clip_id)
    if audio_track.kind is not TrackKind.AUDIO:
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Linked audio Clip must be on an audio Track",
            entity_id=audio_clip.id,
        )
    if audio_clip.asset_id != visible_clip.asset_id:
        raise CoreError(
            ErrorCode.INVALID_AV_LINK,
            "Linked preview Clips must reference the same Asset",
            entity_id=link.id,
        )

    audio_asset = project.get_asset(audio_clip.asset_id)
    audio_stream = audio_asset.get_stream(audio_clip.stream_id)
    if not isinstance(audio_stream, AudioStream):
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Linked audio Clip must reference an AudioStream",
            entity_id=audio_clip.id,
        )

    source_start = audio_clip.source_range.start + (
        at - audio_clip.timeline_range.start
    )
    source_range = TimeRange(source_start, segment_range.duration)
    asset_presentation_range = TimeRange(
        audio_stream.presentation_offset + source_start,
        segment_range.duration,
    )
    return ResolvedPreviewAudioContent(
        timeline_id=timeline.id,
        timeline_range=segment_range,
        link_id=link.id,
        track_id=audio_track.id,
        clip_id=audio_clip.id,
        asset_id=audio_clip.asset_id,
        stream_id=audio_clip.stream_id,
        linked_video_stream_id=visible_clip.stream_id,
        uri=audio_asset.uri,
        source_range=source_range,
        asset_presentation_range=asset_presentation_range,
        declared_sample_rate=audio_stream.sample_rate,
        binding=audio_stream.binding,
        linked_video_binding=visible_stream.binding,
        presentation_offset=audio_stream.presentation_offset,
        linked_video_presentation_offset=visible_stream.presentation_offset,
    )


def has_future_linked_preview_audio(
    project: Project,
    timeline_id: EntityId,
    at: Time = Time.zero(),
) -> bool:
    """Return whether the visible program has linked audio at or after ``at``."""
    cursor = at
    timeline = project.get_timeline(timeline_id)
    while cursor < timeline.duration:
        resolution = resolve_preview_audio_at(project, timeline.id, cursor)
        if isinstance(resolution, ResolvedPreviewAudioContent):
            return True
        if isinstance(resolution, ResolvedPreviewOutsideTimeline):
            return False
        if not isinstance(resolution, ResolvedPreviewAudioSilence):
            return False
        if resolution.timeline_range.end <= cursor:
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Preview audio segment did not advance",
                entity_id=timeline.id,
            )
        cursor = resolution.timeline_range.end
    return False


def _floor_to_edit_rate(at: Time, edit_rate: FrameRate) -> Time:
    frame_position = at.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    frame_count = frame_position.numerator // frame_position.denominator
    return Time.frames(frame_count, edit_rate)


def _next_visual_boundary(
    project: Project,
    timeline: Timeline,
    *,
    at: Time,
    visible_clip_id: EntityId | None,
) -> Time:
    boundaries = {timeline.duration}
    for track in timeline.tracks:
        if track.kind is not TrackKind.VIDEO:
            continue
        for item in track.items:
            if not isinstance(item, MediaClip):
                continue
            for boundary in (item.timeline_range.start, item.timeline_range.end):
                if at < boundary < timeline.duration:
                    boundaries.add(boundary)

    for boundary in sorted(boundaries):
        if boundary >= timeline.duration:
            return timeline.duration
        resolution = resolve_video_at(project, timeline.id, boundary)
        if visible_clip_id is None:
            if isinstance(resolution, ResolvedVideoContent):
                return boundary
            continue
        if (
            not isinstance(resolution, ResolvedVideoContent)
            or resolution.visible.clip_id != visible_clip_id
        ):
            return boundary
    return timeline.duration


def _find_media_clip(timeline: Timeline, clip_id: EntityId) -> tuple[Track, MediaClip]:
    for track in timeline.tracks:
        for item in track.items:
            if item.id != clip_id:
                continue
            if not isinstance(item, MediaClip):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Preview audio link member must be a MediaClip",
                    entity_id=clip_id,
                )
            return track, item
    raise CoreError(
        ErrorCode.ENTITY_NOT_FOUND,
        "Preview audio link member was not found",
        entity_id=clip_id,
    )


__all__ = [
    "PreviewAudioResolution",
    "PreviewAudioSilenceReason",
    "ResolvedPreviewAudioContent",
    "ResolvedPreviewAudioSilence",
    "ResolvedPreviewOutsideTimeline",
    "has_future_linked_preview_audio",
    "resolve_preview_audio_at",
]
