from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from movix.core import (
    ConformPolicy,
    FrameRate,
    LocalSemanticMediaTarget,
    ProgramCanvas,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media import (
    AudioOutputSpec,
    AudioSampleFormat,
    audio_sample_index_at_or_after,
    resolve_audio_sample_window,
)
from movix.program import (
    ProgramAudioSilence,
    ProgramAudioSpan,
    ProgramEvaluationSuccess,
    ProgramFullSemantics,
    ProgramSilenceReason,
    ProgramSegment,
    ProgramSourceDependency,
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
    program: ProgramEvaluationSuccess,
    preset_id: ExportPresetId,
) -> ExportPlan:
    """Build the backend plan from one exact admitted FULL Program result."""
    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be an exact ProgramEvaluationSuccess")
    semantics = program.semantics
    if not isinstance(semantics, ProgramFullSemantics):
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "Export requires FULL Program semantics",
        )
    header = semantics.header
    if semantics.is_empty or header.eos <= Time.zero():
        raise _export_plan_error(
            ExportPlanErrorCode.NO_VIDEO_PROGRAM,
            "Program has no visible video content",
            entity_id=program.correlation.graph_id,
        )
    preset = _canvas_preset(
        get_export_preset(preset_id, header.edit_rate),
        header.canvas_intent.canvas,
    )
    dependencies = {value.source: value for value in program.source_dependencies}
    segments = tuple(
        _program_render_segment(value, dependencies)
        for value in semantics.segments
    )
    if not any(segment.video is not None for segment in segments):
        raise _export_plan_error(
            ExportPlanErrorCode.NO_VIDEO_PROGRAM,
            "Program has no visible video content",
            entity_id=program.correlation.graph_id,
        )
    duration = header.eos
    _validate_partition(segments, duration)
    video_frame_count = video_frame_index_at_or_after(duration, header.edit_rate)
    encoded_duration = Time.frames(video_frame_count, header.edit_rate)
    timeline_audio_frame_count = audio_sample_index_at_or_after(
        duration,
        EXPORT_AUDIO_SAMPLE_RATE,
    )
    audio_frame_count = audio_sample_index_at_or_after(
        encoded_duration,
        EXPORT_AUDIO_SAMPLE_RATE,
    )
    return ExportPlan(
        plan_version=EXPORT_PLAN_VERSION,
        project_id=program.correlation.project_id,
        timeline_id=program.correlation.graph_id,
        timeline_duration=duration,
        encoded_duration=encoded_duration,
        video_frame_count=video_frame_count,
        timeline_audio_frame_count=timeline_audio_frame_count,
        audio_frame_count=audio_frame_count,
        has_audio_stream=any(segment.audio is not None for segment in segments),
        preset=preset,
        segments=segments,
        audio_padding_window=(
            _audio_output_window(TimeRange.from_start_end(duration, encoded_duration))
            if duration < encoded_duration
            else None
        ),
        source_revision_requests=_source_revision_requests(segments),
    )


def _program_render_segment(
    segment: ProgramSegment,
    dependencies: dict[object, ProgramSourceDependency],
) -> RenderSegment:
    timeline_range = segment.timeline_range
    if segment.video is None:
        return _silence_segment(
            timeline_range,
            ExportAudioSilenceReason.VIDEO_GAP,
        )
    video_span = segment.video
    video_dependency = dependencies[video_span.source]
    video_target = video_dependency.semantic_media_target
    if not isinstance(video_target, LocalSemanticMediaTarget):
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "Export Program contains a non-local media target",
            entity_id=video_span.source.asset_id,
        )
    video = VideoRenderSource(
        track_id=video_span.track_id,
        clip_id=video_span.clip_id,
        asset_id=video_span.source.asset_id,
        stream_id=video_span.source.stream_id,
        media_target=video_target,
        binding=video_dependency.binding,
        presentation_offset=video_dependency.presentation_offset,
        source_range=video_span.source_range,
        conform=video_span.conform,
        frame_rate=video_dependency.frame_rate,
        frame_rate_mode=video_dependency.frame_rate_mode,
        stream_duration=video_dependency.declared_duration,
        display_transform=video_dependency.display_transform,
    )
    audio_span = segment.audio
    if isinstance(audio_span, ProgramAudioSilence):
        reason = {
            ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED: (
                ExportAudioSilenceReason.VISIBLE_VIDEO_UNLINKED
            ),
            ProgramSilenceReason.VIDEO_ONLY_ASSET: (
                ExportAudioSilenceReason.VIDEO_ONLY_ASSET
            ),
            ProgramSilenceReason.PROGRAM_GAP: ExportAudioSilenceReason.VIDEO_GAP,
        }[audio_span.reason]
        return RenderSegment(
            timeline_range,
            video,
            None,
            _audio_output_window(timeline_range),
            reason,
        )
    if not isinstance(audio_span, ProgramAudioSpan):
        raise TypeError("Program segment audio has an unsupported value")
    audio_dependency = dependencies[audio_span.source]
    linked_video_dependency = dependencies[audio_span.linked_video_source]
    audio_target = audio_dependency.semantic_media_target
    if not isinstance(audio_target, LocalSemanticMediaTarget):
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "Export Program contains a non-local media target",
            entity_id=audio_span.source.asset_id,
        )
    sample_window = (
        resolve_audio_sample_window(
            timeline_range=timeline_range,
            source_range=audio_span.source_range,
            source_sample_rate=audio_dependency.declared_sample_rate,
            output_spec=_AUDIO_OUTPUT_SPEC,
        )
        if audio_dependency.declared_sample_rate is not None
        else None
    )
    audio = AudioRenderSource(
        link_id=audio_span.link_id,
        track_id=audio_span.track_id,
        clip_id=audio_span.clip_id,
        asset_id=audio_span.source.asset_id,
        stream_id=audio_span.source.stream_id,
        linked_video_stream_id=audio_span.linked_video_source.stream_id,
        media_target=audio_target,
        binding=audio_dependency.binding,
        linked_video_binding=linked_video_dependency.binding,
        presentation_offset=audio_dependency.presentation_offset,
        linked_video_presentation_offset=linked_video_dependency.presentation_offset,
        source_range=audio_span.source_range,
        declared_sample_rate=audio_dependency.declared_sample_rate,
        source_sample_window=sample_window,
    )
    return RenderSegment(
        timeline_range,
        video,
        audio,
        _audio_output_window(timeline_range),
        None,
    )


def _canvas_preset(preset: ExportPreset, canvas: ProgramCanvas) -> ExportPreset:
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
        LocalSemanticMediaTarget,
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
            requirements.setdefault(source.media_target, {})[
                (source.asset_id, source.stream_id, kind)
            ] = requirement
    return tuple(
        SourceRevisionRequest(
            media_target=media_target,
            streams=tuple(
                by_identity[key]
                for key in sorted(
                    by_identity,
                    key=lambda value: (value[0], value[1], value[2].value),
                )
            ),
        )
        for media_target, by_identity in sorted(
            requirements.items(),
            key=lambda item: (
                item[0].path_flavor.value,
                item[0].normalized_absolute_path,
            ),
        )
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


def _ceil_fraction(value: Fraction) -> int:
    return -(-value.numerator // value.denominator)


__all__ = [
    "build_export_plan",
    "get_export_preset",
    "resolve_export_video_frame",
    "video_frame_index_at_or_after",
]
