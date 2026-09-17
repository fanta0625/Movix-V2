from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import TypeAlias

from ._types import EntityId
from .enums import ConformPolicy, TrackKind
from .errors import CoreError, ErrorCode
from ._target_project import Project
from .models import MediaClip, VideoStream
from .time import FrameRate, Time


@dataclass(frozen=True, slots=True)
class ResolvedVideoLayer:
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    source_time: Time
    sample_time: Time
    source_frame: int | None
    conform: ConformPolicy


@dataclass(frozen=True, slots=True)
class ResolvedVideoContent:
    timeline_id: EntityId
    timeline_time: Time
    layers: tuple[ResolvedVideoLayer, ...]

    @property
    def visible(self) -> ResolvedVideoLayer:
        return self.layers[-1]


@dataclass(frozen=True, slots=True)
class ResolvedVideoGap:
    timeline_id: EntityId
    timeline_time: Time


@dataclass(frozen=True, slots=True)
class ResolvedVideoOutsideTimeline:
    timeline_id: EntityId
    timeline_time: Time
    timeline_duration: Time


VideoTimeResolution: TypeAlias = (
    ResolvedVideoContent | ResolvedVideoGap | ResolvedVideoOutsideTimeline
)


def resolve_video_at(
    project: Project,
    timeline_id: EntityId,
    at: Time,
) -> VideoTimeResolution:
    """Resolve Timeline time to immutable video-layer sampling information."""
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
            "Resolver time must be a non-negative Time",
            entity_id=timeline.id,
            path="at",
            details={"at": repr(at)},
        )

    duration = timeline.duration
    if at >= duration:
        return ResolvedVideoOutsideTimeline(
            timeline_id=timeline.id,
            timeline_time=at,
            timeline_duration=duration,
        )

    edit_rate = project.sequence.program_settings.edit_rate
    if not edit_rate.is_aligned(at):
        raise CoreError(
            ErrorCode.FRAME_MISALIGNED,
            "Resolver time must align to ProgramSettings edit_rate",
            entity_id=timeline.id,
            path="at",
            details={"edit_rate": repr(edit_rate)},
        )

    layers: list[ResolvedVideoLayer] = []
    for track in timeline.tracks:
        if track.kind != TrackKind.VIDEO:
            continue
        for item in track.items:
            if not item.timeline_range.contains(at):
                continue
            if not isinstance(item, MediaClip):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Video Track item must be a MediaClip",
                    entity_id=item.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                )
            layers.append(_resolve_layer(project, timeline.id, track.id, item, at))
            break

    if not layers:
        return ResolvedVideoGap(
            timeline_id=timeline.id,
            timeline_time=at,
        )
    return ResolvedVideoContent(
        timeline_id=timeline.id,
        timeline_time=at,
        layers=tuple(layers),
    )


def resolve_clip_video_sample(
    project: Project,
    clip_id: EntityId,
    at: Time,
) -> ResolvedVideoLayer:
    """Resolve one exact Clip's Timeline time to its video sampling info.

    Unlike :func:`resolve_video_at`, this resolves the requested Clip itself
    instead of the visible top-most layer, so a Timeline filmstrip sample can
    always be traced to the owning Clip's own source mapping even when the
    Clip is occluded by another track. It shares the same conform/source
    mapping implementation, so both routes cannot disagree.
    """
    if not isinstance(project, Project):
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "project must be a Project",
            details={"project_type": type(project).__name__},
        )
    if not isinstance(clip_id, str) or not clip_id:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "clip_id must be a non-empty string",
            details={"clip_id": repr(clip_id)},
        )
    if not isinstance(at, Time) or at < Time.zero():
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Resolver time must be a non-negative Time",
            entity_id=clip_id,
            path="at",
            details={"at": repr(at)},
        )
    timeline = project.get_timeline(project.sequence.timeline_id)
    for track in timeline.tracks:
        if track.kind != TrackKind.VIDEO:
            continue
        for item in track.items:
            if item.id != clip_id:
                continue
            if not isinstance(item, MediaClip):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Video Track item must be a MediaClip",
                    entity_id=item.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                )
            if not item.timeline_range.contains(at):
                raise CoreError(
                    ErrorCode.INVALID_TIME,
                    "Clip sample time must fall inside its timeline range",
                    entity_id=item.id,
                    path="timeline_range",
                    details={"at": repr(at)},
                )
            return _resolve_layer(project, timeline.id, track.id, item, at)
    raise CoreError(
        ErrorCode.ENTITY_NOT_FOUND,
        "Video Clip was not found on the current Timeline",
        entity_id=clip_id,
        path=f"timelines.{timeline.id}",
        details={"entity_type": "video_clip"},
    )


def _resolve_layer(
    project: Project,
    timeline_id: EntityId,
    track_id: EntityId,
    clip: MediaClip,
    at: Time,
) -> ResolvedVideoLayer:
    asset = project.get_asset(clip.asset_id)
    stream = asset.get_stream(clip.stream_id)
    if not isinstance(stream, VideoStream):
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Video Track MediaClip must reference a VideoStream",
            entity_id=clip.id,
            path=f"timelines.{timeline_id}.tracks.{track_id}",
            details={"stream_id": stream.id, "stream_kind": stream.kind.value},
        )

    source_time = clip.source_range.start + (at - clip.timeline_range.start)
    if stream.duration is not None and source_time >= stream.duration:
        raise CoreError(
            ErrorCode.SOURCE_OUT_OF_BOUNDS,
            "Resolved source time exceeds the source stream duration",
            entity_id=clip.id,
            path="source_range",
            details={"stream_duration": repr(stream.duration)},
        )

    if clip.conform == ConformPolicy.NONE:
        sample_time = source_time
        source_frame = _aligned_source_frame(stream.frame_rate, clip, source_time)
    elif clip.conform == ConformPolicy.NEAREST_FRAME:
        if stream.frame_rate is None:
            raise CoreError(
                ErrorCode.UNSUPPORTED_CONFORM,
                "nearest_frame requires a known source frame_rate",
                entity_id=clip.id,
            )
        source_frame = _nearest_source_frame(
            source_time,
            stream.frame_rate,
            stream.duration,
        )
        sample_time = Time.frames(source_frame, stream.frame_rate)
    else:
        raise CoreError(
            ErrorCode.UNSUPPORTED_CONFORM,
            "Resolver does not support this conform policy",
            entity_id=clip.id,
            details={"conform": repr(clip.conform)},
        )

    return ResolvedVideoLayer(
        track_id=track_id,
        clip_id=clip.id,
        asset_id=clip.asset_id,
        stream_id=clip.stream_id,
        source_time=source_time,
        sample_time=sample_time,
        source_frame=source_frame,
        conform=clip.conform,
    )


def _aligned_source_frame(
    frame_rate: FrameRate | None,
    clip: MediaClip,
    source_time: Time,
) -> int | None:
    if frame_rate is None:
        return None
    frame_position = source_time.to_fraction() * _rate_fraction(frame_rate)
    if frame_position.denominator != 1:
        raise CoreError(
            ErrorCode.FRAME_MISALIGNED,
            "conform=none source time must align to the source frame_rate",
            entity_id=clip.id,
            path="source_range",
            details={"source_rate": repr(frame_rate)},
        )
    return frame_position.numerator


def _nearest_source_frame(
    source_time: Time,
    frame_rate: FrameRate,
    stream_duration: Time | None,
) -> int:
    position = source_time.to_fraction() * _rate_fraction(frame_rate)
    earlier = position.numerator // position.denominator
    remainder = position.numerator % position.denominator
    nearest = earlier if remainder * 2 <= position.denominator else earlier + 1

    if stream_duration is None:
        return nearest

    end_position = stream_duration.to_fraction() * _rate_fraction(frame_rate)
    last_frame = _ceil_fraction(end_position) - 1
    return min(nearest, last_frame)


def _rate_fraction(frame_rate: FrameRate) -> Fraction:
    return Fraction(frame_rate.numerator, frame_rate.denominator)


def _ceil_fraction(value: Fraction) -> int:
    return -(-value.numerator // value.denominator)
