from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from movix.core import (
    AudioStream,
    ConformPolicy,
    CoreError,
    FrameRate,
    MediaClip,
    Project,
    ResolvedVideoContent,
    ResolvedVideoGap,
    StreamKind,
    Time,
    TimeRange,
    Track,
    TrackKind,
    VideoStream,
    resolve_video_at,
)
from movix.media import (
    AudioOutputSpec,
    AudioSampleFormat,
    audio_sample_index_at_or_after,
    resolve_audio_sample_window,
)

from .errors import ExportPlanError, ExportPlanErrorCode, _export_plan_error
from .models import (
    AudioOutputWindow,
    AudioRenderSource,
    EXPORT_AUDIO_SAMPLE_RATE,
    EXPORT_PLAN_VERSION,
    ExportAudioSilenceReason,
    ExportAudioSpec,
    ExportFitMode,
    ExportPlan,
    ExportPreset,
    ExportPresetId,
    ExportVideoFrameKind,
    ExportVideoFrameTarget,
    ExportVideoSpec,
    OutputColorContract,
    RenderSegment,
    SourceRevisionRequest,
    SourceStreamRequirement,
    VideoRenderSource,
)


_SUPPORTED_FRAME_RATES = frozenset(
    {
        Fraction(24_000, 1_001),
        Fraction(24, 1),
        Fraction(25, 1),
        Fraction(30_000, 1_001),
        Fraction(30, 1),
        Fraction(50, 1),
        Fraction(60_000, 1_001),
        Fraction(60, 1),
    }
)
_AUDIO_OUTPUT_SPEC = AudioOutputSpec(
    sample_rate=EXPORT_AUDIO_SAMPLE_RATE,
    channel_count=2,
    sample_format=AudioSampleFormat.INT16,
)


def get_export_preset(
    preset_id: ExportPresetId,
    frame_rate: FrameRate,
) -> ExportPreset:
    if not isinstance(preset_id, ExportPresetId):
        raise _export_plan_error(
            ExportPlanErrorCode.PRESET_UNSUPPORTED,
            "Export preset must be selected explicitly",
            details={"preset_id": preset_id},
        )
    if not isinstance(frame_rate, FrameRate):
        raise _export_plan_error(
            ExportPlanErrorCode.FRAME_RATE_UNSUPPORTED,
            "Export frame rate must be a FrameRate",
            details={"frame_rate": frame_rate},
        )
    rate = Fraction(frame_rate.numerator, frame_rate.denominator)
    if rate not in _SUPPORTED_FRAME_RATES:
        raise _export_plan_error(
            ExportPlanErrorCode.FRAME_RATE_UNSUPPORTED,
            "Timeline edit rate is not supported by the v0.11 presets",
            details={
                "frame_rate_numerator": frame_rate.numerator,
                "frame_rate_denominator": frame_rate.denominator,
            },
        )

    if preset_id is ExportPresetId.LANDSCAPE_1080P_V0_1:
        width, height = 1_920, 1_080
    elif preset_id is ExportPresetId.PORTRAIT_1080P_V0_1:
        width, height = 1_080, 1_920
    else:  # pragma: no cover - exhaustive guard for future enum extension
        raise _export_plan_error(
            ExportPlanErrorCode.PRESET_UNSUPPORTED,
            "Export preset is not supported",
            details={"preset_id": preset_id.value},
        )

    return ExportPreset(
        id=preset_id,
        container="mp4",
        video_codec="h264",
        audio_codec="aac_lc",
        video=ExportVideoSpec(
            width=width,
            height=height,
            frame_rate=frame_rate,
            pixel_format="yuv420p",
            fit_mode=ExportFitMode.FIT,
            output_color_contract=OutputColorContract(),
        ),
        audio=ExportAudioSpec(),
    )


def video_frame_index_at_or_after(at: Time, frame_rate: FrameRate) -> int:
    if not isinstance(at, Time) or at < Time.zero():
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "Video grid time must be a non-negative Time",
            details={"at": at},
        )
    if not isinstance(frame_rate, FrameRate):
        raise _export_plan_error(
            ExportPlanErrorCode.FRAME_RATE_UNSUPPORTED,
            "Video grid rate must be a FrameRate",
            details={"frame_rate": frame_rate},
        )
    position = at.to_fraction() * Fraction(
        frame_rate.numerator,
        frame_rate.denominator,
    )
    return _ceil_fraction(position)


def build_export_plan(
    project: Project,
    timeline_id: str,
    preset_id: ExportPresetId,
) -> ExportPlan:
    if not isinstance(project, Project):
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "project must be a Project",
            details={"project_type": type(project).__name__},
        )
    try:
        project.validate()
        timeline = project.get_timeline(timeline_id)
    except CoreError as error:
        raise _from_core_error(error) from error

    edit_rate = project.sequence.program_settings.edit_rate
    preset = _program_canvas_preset(
        get_export_preset(preset_id, edit_rate),
        project,
    )
    duration = timeline.duration
    if duration <= Time.zero():
        raise _export_plan_error(
            ExportPlanErrorCode.NO_VIDEO_PROGRAM,
            "Timeline has no visible video program",
            entity_id=timeline.id,
        )

    boundaries = {Time.zero(), duration}
    for track in timeline.tracks:
        if track.kind is not TrackKind.VIDEO:
            continue
        for item in track.items:
            if not isinstance(item, MediaClip):
                raise _export_plan_error(
                    ExportPlanErrorCode.UNSUPPORTED_ITEM,
                    "v0.11 only supports MediaClip items on video Tracks",
                    entity_id=item.id,
                )
            boundaries.add(item.timeline_range.start)
            boundaries.add(item.timeline_range.end)

    ordered = sorted(boundaries)
    segments: list[RenderSegment] = []
    has_video_content = False
    for start, end in zip(ordered, ordered[1:]):
        if start >= end:
            continue
        timeline_range = TimeRange.from_start_end(start, end)
        try:
            video_resolution = resolve_video_at(project, timeline.id, start)
            if isinstance(video_resolution, ResolvedVideoContent):
                has_video_content = True
                segment = _content_segment(
                    project,
                    timeline,
                    timeline_range,
                    video_resolution,
                )
            elif isinstance(video_resolution, ResolvedVideoGap):
                segment = _silence_segment(
                    timeline_range,
                    ExportAudioSilenceReason.VIDEO_GAP,
                )
            else:
                raise AssertionError("Plan boundary unexpectedly resolved outside")
        except CoreError as error:
            raise _from_core_error(error) from error
        if segments and _can_merge(segments[-1], segment):
            segments[-1] = _merge_segments(segments[-1], segment)
        else:
            segments.append(segment)

    if not has_video_content:
        raise _export_plan_error(
            ExportPlanErrorCode.NO_VIDEO_PROGRAM,
            "Timeline has no visible video program",
            entity_id=timeline.id,
        )

    _validate_partition(tuple(segments), duration)
    video_frame_count = video_frame_index_at_or_after(duration, edit_rate)
    encoded_duration = Time.frames(video_frame_count, edit_rate)
    timeline_audio_frame_count = audio_sample_index_at_or_after(
        duration,
        EXPORT_AUDIO_SAMPLE_RATE,
    )
    audio_frame_count = audio_sample_index_at_or_after(
        encoded_duration,
        EXPORT_AUDIO_SAMPLE_RATE,
    )
    audio_padding_window = (
        _audio_output_window(TimeRange.from_start_end(duration, encoded_duration))
        if duration < encoded_duration
        else None
    )
    has_audio_stream = any(segment.audio is not None for segment in segments)

    return ExportPlan(
        plan_version=EXPORT_PLAN_VERSION,
        project_id=project.id,
        timeline_id=timeline.id,
        timeline_duration=duration,
        encoded_duration=encoded_duration,
        video_frame_count=video_frame_count,
        timeline_audio_frame_count=timeline_audio_frame_count,
        audio_frame_count=audio_frame_count,
        has_audio_stream=has_audio_stream,
        preset=preset,
        segments=tuple(segments),
        audio_padding_window=audio_padding_window,
        source_revision_requests=_source_revision_requests(tuple(segments)),
    )


def _program_canvas_preset(preset: ExportPreset, project: Project) -> ExportPreset:
    """Derive delivery raster from the frozen ProgramSettings owner."""

    canvas = project.sequence.program_settings.canvas
    if canvas.pixel_aspect_ratio != Fraction(1, 1):
        raise _export_plan_error(
            ExportPlanErrorCode.PRESET_UNSUPPORTED,
            "The current export profile requires a square-pixel Program Canvas",
            details={
                "pixel_aspect_ratio_numerator": canvas.pixel_aspect_ratio.numerator,
                "pixel_aspect_ratio_denominator": canvas.pixel_aspect_ratio.denominator,
            },
        )
    if canvas.width_pixels % 2 != 0 or canvas.height_pixels % 2 != 0:
        raise _export_plan_error(
            ExportPlanErrorCode.PRESET_UNSUPPORTED,
            "The current export profile requires an even-sized Program Canvas",
            details={
                "width_pixels": canvas.width_pixels,
                "height_pixels": canvas.height_pixels,
            },
        )
    return replace(
        preset,
        video=replace(
            preset.video,
            width=canvas.width_pixels,
            height=canvas.height_pixels,
        ),
    )


def resolve_export_video_frame(
    plan: ExportPlan,
    frame_index: int,
) -> ExportVideoFrameTarget:
    if not isinstance(plan, ExportPlan):
        raise TypeError("plan must be an ExportPlan")
    if (
        isinstance(frame_index, bool)
        or not isinstance(frame_index, int)
        or not 0 <= frame_index < plan.video_frame_count
    ):
        raise _export_plan_error(
            ExportPlanErrorCode.FRAME_INDEX_OUT_OF_RANGE,
            "Output video frame index is outside the ExportPlan",
            details={
                "frame_index": frame_index,
                "video_frame_count": plan.video_frame_count,
            },
        )
    timeline_time = Time.frames(frame_index, plan.preset.video.frame_rate)
    segment_index, segment = _segment_at(plan, timeline_time)
    if segment.video is None:
        return ExportVideoFrameTarget(
            frame_index=frame_index,
            timeline_time=timeline_time,
            segment_index=segment_index,
            kind=ExportVideoFrameKind.BLACK,
        )

    source = segment.video
    source_time = source.source_range.start + (
        timeline_time - segment.timeline_range.start
    )
    if source.conform is ConformPolicy.NONE:
        sample_time = source_time
        source_frame = _aligned_source_frame(source, source_time)
    elif source.conform is ConformPolicy.NEAREST_FRAME:
        if source.frame_rate is None:
            raise _export_plan_error(
                ExportPlanErrorCode.INVALID_PROJECT,
                "nearest_frame requires a known source frame rate",
                entity_id=source.clip_id,
            )
        source_frame = _nearest_source_frame(
            source_time,
            source.frame_rate,
            source.stream_duration,
        )
        sample_time = Time.frames(source_frame, source.frame_rate)
    else:  # pragma: no cover - Core currently has only two conform policies
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "ExportPlan contains an unsupported conform policy",
            entity_id=source.clip_id,
        )
    return ExportVideoFrameTarget(
        frame_index=frame_index,
        timeline_time=timeline_time,
        segment_index=segment_index,
        kind=ExportVideoFrameKind.CONTENT,
        source_time=source_time,
        sample_time=sample_time,
        source_frame=source_frame,
    )


def _content_segment(
    project: Project,
    timeline: object,
    timeline_range: TimeRange,
    resolution: ResolvedVideoContent,
) -> RenderSegment:
    visible = resolution.visible
    visible_clip = timeline.get_item(visible.clip_id)
    if not isinstance(visible_clip, MediaClip):
        raise AssertionError("Core video resolver returned a non-MediaClip")
    video_asset = project.get_asset(visible.asset_id)
    video_stream = video_asset.get_stream(visible.stream_id)
    if not isinstance(video_stream, VideoStream):
        raise AssertionError("Core video resolver returned a non-video stream")
    video_source = VideoRenderSource(
        track_id=visible.track_id,
        clip_id=visible.clip_id,
        asset_id=visible.asset_id,
        stream_id=visible.stream_id,
        uri=video_asset.uri,
        binding=video_stream.binding,
        presentation_offset=video_stream.presentation_offset,
        source_range=TimeRange(visible.source_time, timeline_range.duration),
        conform=visible.conform,
        frame_rate=video_stream.frame_rate,
        frame_rate_mode=video_stream.frame_rate_mode,
        stream_duration=video_stream.duration,
        display_transform=video_stream.display_transform,
    )

    link = timeline.find_av_clip_link_for_clip(visible.clip_id)
    if link is None:
        reason = (
            ExportAudioSilenceReason.VISIBLE_VIDEO_UNLINKED
            if any(isinstance(stream, AudioStream) for stream in video_asset.streams)
            else ExportAudioSilenceReason.VIDEO_ONLY_ASSET
        )
        return RenderSegment(
            timeline_range=timeline_range,
            video=video_source,
            audio=None,
            audio_output_window=_audio_output_window(timeline_range),
            audio_silence_reason=reason,
        )

    audio_track, audio_clip = _find_media_clip(timeline, link.audio_clip_id)
    audio_asset = project.get_asset(audio_clip.asset_id)
    audio_stream = audio_asset.get_stream(audio_clip.stream_id)
    if not isinstance(audio_stream, AudioStream):
        raise AssertionError("Validated AVClipLink audio member is not audio")
    source_start = audio_clip.source_range.start + (
        timeline_range.start - audio_clip.timeline_range.start
    )
    source_range = TimeRange(source_start, timeline_range.duration)
    sample_window = (
        resolve_audio_sample_window(
            timeline_range=timeline_range,
            source_range=source_range,
            source_sample_rate=audio_stream.sample_rate,
            output_spec=_AUDIO_OUTPUT_SPEC,
        )
        if audio_stream.sample_rate is not None
        else None
    )
    audio_source = AudioRenderSource(
        link_id=link.id,
        track_id=audio_track.id,
        clip_id=audio_clip.id,
        asset_id=audio_clip.asset_id,
        stream_id=audio_clip.stream_id,
        linked_video_stream_id=visible.stream_id,
        uri=audio_asset.uri,
        binding=audio_stream.binding,
        linked_video_binding=video_stream.binding,
        presentation_offset=audio_stream.presentation_offset,
        linked_video_presentation_offset=video_stream.presentation_offset,
        source_range=source_range,
        declared_sample_rate=audio_stream.sample_rate,
        source_sample_window=sample_window,
    )
    return RenderSegment(
        timeline_range=timeline_range,
        video=video_source,
        audio=audio_source,
        audio_output_window=_audio_output_window(timeline_range),
        audio_silence_reason=None,
    )


def _silence_segment(
    timeline_range: TimeRange,
    reason: ExportAudioSilenceReason,
) -> RenderSegment:
    return RenderSegment(
        timeline_range=timeline_range,
        video=None,
        audio=None,
        audio_output_window=_audio_output_window(timeline_range),
        audio_silence_reason=reason,
    )


def _audio_output_window(timeline_range: TimeRange) -> AudioOutputWindow:
    return AudioOutputWindow(
        timeline_range=timeline_range,
        sample_rate=EXPORT_AUDIO_SAMPLE_RATE,
        start_frame=audio_sample_index_at_or_after(
            timeline_range.start,
            EXPORT_AUDIO_SAMPLE_RATE,
        ),
        end_frame=audio_sample_index_at_or_after(
            timeline_range.end,
            EXPORT_AUDIO_SAMPLE_RATE,
        ),
    )


def _find_media_clip(timeline: object, clip_id: str) -> tuple[Track, MediaClip]:
    for track in timeline.tracks:
        for item in track.items:
            if item.id == clip_id:
                if not isinstance(item, MediaClip):
                    raise AssertionError("Validated AVClipLink member is not MediaClip")
                return track, item
    raise AssertionError("Validated AVClipLink member was not found")


def _can_merge(left: RenderSegment, right: RenderSegment) -> bool:
    if left.timeline_range.end != right.timeline_range.start:
        return False
    if left.audio_silence_reason is not right.audio_silence_reason:
        return False
    if not _same_video_source(left.video, right.video):
        return False
    if not _same_audio_source(left.audio, right.audio):
        return False
    return True


def _same_video_source(
    left: VideoRenderSource | None,
    right: VideoRenderSource | None,
) -> bool:
    if left is None or right is None:
        return left is right
    return (
        replace(left, source_range=right.source_range) == right
        and left.source_range.end == right.source_range.start
    )


def _same_audio_source(
    left: AudioRenderSource | None,
    right: AudioRenderSource | None,
) -> bool:
    if left is None or right is None:
        return left is right
    return (
        replace(
            left,
            source_range=right.source_range,
            source_sample_window=right.source_sample_window,
        )
        == right
        and left.source_range.end == right.source_range.start
    )


def _merge_segments(left: RenderSegment, right: RenderSegment) -> RenderSegment:
    timeline_range = TimeRange.from_start_end(
        left.timeline_range.start,
        right.timeline_range.end,
    )
    video = (
        replace(
            left.video,
            source_range=TimeRange.from_start_end(
                left.video.source_range.start,
                right.video.source_range.end,
            ),
        )
        if left.video is not None and right.video is not None
        else None
    )
    audio: AudioRenderSource | None = None
    if left.audio is not None and right.audio is not None:
        source_range = TimeRange.from_start_end(
            left.audio.source_range.start,
            right.audio.source_range.end,
        )
        sample_window = (
            resolve_audio_sample_window(
                timeline_range=timeline_range,
                source_range=source_range,
                source_sample_rate=left.audio.declared_sample_rate,
                output_spec=_AUDIO_OUTPUT_SPEC,
            )
            if left.audio.declared_sample_rate is not None
            else None
        )
        audio = replace(
            left.audio,
            source_range=source_range,
            source_sample_window=sample_window,
        )
    return RenderSegment(
        timeline_range=timeline_range,
        video=video,
        audio=audio,
        audio_output_window=_audio_output_window(timeline_range),
        audio_silence_reason=left.audio_silence_reason,
    )


def _validate_partition(segments: tuple[RenderSegment, ...], duration: Time) -> None:
    cursor = Time.zero()
    previous_audio_end = 0
    for index, segment in enumerate(segments):
        if segment.timeline_range.start != cursor:
            raise _export_plan_error(
                ExportPlanErrorCode.INVALID_PROJECT,
                "RenderSegments must continuously partition the Timeline",
                details={"segment_index": index, "cursor": cursor},
            )
        if segment.audio_output_window.start_frame != previous_audio_end:
            raise _export_plan_error(
                ExportPlanErrorCode.INVALID_PROJECT,
                "RenderSegment audio windows must be continuous",
                details={"segment_index": index},
            )
        cursor = segment.timeline_range.end
        previous_audio_end = segment.audio_output_window.end_frame
    if cursor != duration:
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "RenderSegments must cover the complete Timeline duration",
            details={"cursor": cursor, "timeline_duration": duration},
        )


def _source_revision_requests(
    segments: tuple[RenderSegment, ...],
) -> tuple[SourceRevisionRequest, ...]:
    requirements: dict[
        str,
        dict[tuple[str, str, StreamKind], SourceStreamRequirement],
    ] = {}
    for segment in segments:
        sources = (segment.video, segment.audio)
        for source in sources:
            if source is None:
                continue
            kind = StreamKind.VIDEO if isinstance(source, VideoRenderSource) else StreamKind.AUDIO
            requirement = SourceStreamRequirement(
                asset_id=source.asset_id,
                core_stream_id=source.stream_id,
                kind=kind,
                binding=source.binding,
            )
            requirements.setdefault(source.uri, {})[
                (source.asset_id, source.stream_id, kind)
            ] = requirement
    return tuple(
        SourceRevisionRequest(
            uri=uri,
            streams=tuple(
                by_identity[key]
                for key in sorted(
                    by_identity,
                    key=lambda value: (value[0], value[1], value[2].value),
                )
            ),
        )
        for uri, by_identity in sorted(requirements.items())
    )


def _segment_at(plan: ExportPlan, at: Time) -> tuple[int, RenderSegment]:
    for index, segment in enumerate(plan.segments):
        if segment.timeline_range.contains(at):
            return index, segment
    raise _export_plan_error(
        ExportPlanErrorCode.FRAME_INDEX_OUT_OF_RANGE,
        "Output frame does not resolve inside the Timeline program",
        details={"timeline_time": at},
    )


def _aligned_source_frame(
    source: VideoRenderSource,
    source_time: Time,
) -> int | None:
    if source.frame_rate is None:
        return None
    position = source_time.to_fraction() * Fraction(
        source.frame_rate.numerator,
        source.frame_rate.denominator,
    )
    if position.denominator != 1:
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "conform=none source time must align to the source frame rate",
            entity_id=source.clip_id,
            path="source_range",
            details={"source_time": source_time, "source_rate": source.frame_rate},
        )
    return position.numerator


def _nearest_source_frame(
    source_time: Time,
    frame_rate: FrameRate,
    stream_duration: Time | None,
) -> int:
    position = source_time.to_fraction() * Fraction(
        frame_rate.numerator,
        frame_rate.denominator,
    )
    earlier = position.numerator // position.denominator
    remainder = position.numerator % position.denominator
    nearest = earlier if remainder * 2 <= position.denominator else earlier + 1
    if stream_duration is None:
        return nearest
    end_position = stream_duration.to_fraction() * Fraction(
        frame_rate.numerator,
        frame_rate.denominator,
    )
    return min(nearest, _ceil_fraction(end_position) - 1)


def _from_core_error(error: CoreError) -> ExportPlanError:
    return _export_plan_error(
        ExportPlanErrorCode.INVALID_PROJECT,
        "Project cannot be converted into an ExportPlan",
        entity_id=error.entity_id,
        path=error.path,
        details={"core_error_code": error.code.value},
    )


def _ceil_fraction(value: Fraction) -> int:
    return -(-value.numerator // value.denominator)


__all__ = [
    "build_export_plan",
    "get_export_preset",
    "resolve_export_video_frame",
    "video_frame_index_at_or_after",
]
