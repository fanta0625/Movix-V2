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
    LutLibrary,
    LutResourceError,
    audio_sample_index_at_or_after,
    resolve_audio_sample_window,
    resolve_creative_lut,
)
from movix.program import (
    ProgramAudioSpan,
    ProgramCaptionLayer,
    ProgramEvaluationSuccess,
    ProgramFullSemantics,
    ProgramGraphicsLayer,
    ProgramRangeSemantics,
    ProgramSegment,
    ProgramSourceDependency,
)

from .errors import ExportPlanError, ExportPlanErrorCode, _export_plan_error
from .models import (
    AudioOutputWindow,
    AudioRenderSource,
    EXPORT_AUDIO_SAMPLE_RATE,
    EXPORT_PLAN_VERSION,
    ExportAudioSpec,
    ExportLayerFrameTarget,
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
    *,
    lut_library: LutLibrary | None = None,
    timeline_range: TimeRange | None = None,
) -> ExportPlan:
    """Build the backend plan from one exact admitted Program result.

    The Program result may be a FULL evaluation or an explicit RANGE
    evaluation. An explicit range is translated into a zero-based output
    timeline: every RenderSegment is shifted so the output frame grid starts at
    time 0, while the frozen `program_start` keeps Program captions and
    graphics bound to their absolute program time. A range must match the
    Program result it is paired with; a mismatch is a typed plan error rather
    than a silently truncated or extended output.

    Creative LUT content is resolved here, once, from the exact content
    identity each Clip records. The resolved grid becomes part of the frozen
    plan, so a job started afterwards can never read different LUT bytes and a
    missing LUT blocks the plan instead of rendering without it.
    """
    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be an exact ProgramEvaluationSuccess")
    semantics = program.semantics
    header = semantics.header
    program_start, duration = _plan_interval(semantics, timeline_range)
    if isinstance(semantics, ProgramFullSemantics):
        if semantics.is_empty or duration <= Time.zero():
            raise _export_plan_error(
                ExportPlanErrorCode.NO_VIDEO_PROGRAM,
                "Program has no content",
                entity_id=program.correlation.graph_id,
            )
    preset = _canvas_preset(
        get_export_preset(preset_id, header.edit_rate),
        header.canvas_intent.canvas,
    )
    dependencies = {value.source: value for value in program.source_dependencies}
    segments = tuple(
        _shift_render_segment(
            _program_render_segment(value, dependencies, lut_library),
            program_start,
        )
        for value in semantics.segments
    )
    animation_resolutions = _animation_resolutions(semantics.graphics_layers)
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
        has_audio_stream=any(
            segment.audio_contributions for segment in segments
        ),
        preset=preset,
        segments=segments,
        audio_padding_window=(
            _audio_output_window(TimeRange.from_start_end(duration, encoded_duration))
            if duration < encoded_duration
            else None
        ),
        source_revision_requests=_source_revision_requests(segments),
        audio_limiter=program.semantics.header.audio_limiter,
        caption_layers=tuple(semantics.caption_layers),
        graphics_layers=tuple(semantics.graphics_layers),
        animation_resolutions=animation_resolutions,
        program_start=program_start,
    )


def _plan_interval(
    semantics: ProgramFullSemantics | ProgramRangeSemantics,
    timeline_range: TimeRange | None,
) -> tuple[Time, Time]:
    """Return the zero-based offset and duration a plan must encode."""

    if timeline_range is not None and not isinstance(timeline_range, TimeRange):
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "Export timeline range must be a TimeRange or None",
        )
    if isinstance(semantics, ProgramRangeSemantics):
        requested = semantics.requested_range
        if timeline_range is not None and timeline_range != requested:
            raise _export_plan_error(
                ExportPlanErrorCode.INVALID_PROJECT,
                "Export timeline range does not match the Program range",
                details={
                    "requested_start": str(requested.start),
                    "requested_end": str(requested.end),
                },
            )
        return requested.start, requested.duration
    if not isinstance(semantics, ProgramFullSemantics):
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "Export requires FULL or RANGE Program semantics",
        )
    full = TimeRange.from_start_end(Time.zero(), semantics.header.eos)
    if timeline_range is not None and timeline_range != full:
        raise _export_plan_error(
            ExportPlanErrorCode.INVALID_PROJECT,
            "Export timeline range requires a matching Program range result",
            details={
                "range_start": str(timeline_range.start),
                "range_end": str(timeline_range.end),
            },
        )
    return Time.zero(), semantics.header.eos


def _shift_render_segment(
    segment: RenderSegment,
    offset: Time,
) -> RenderSegment:
    """Translate one absolute Program segment onto the zero-based output grid."""

    if offset == Time.zero():
        return segment
    timeline_range = TimeRange.from_start_end(
        segment.timeline_range.start - offset,
        segment.timeline_range.end - offset,
    )
    return replace(
        segment,
        timeline_range=timeline_range,
        audio_output_window=_audio_output_window(timeline_range),
    )


def _animation_resolutions(
    layers: tuple[object, ...],
) -> tuple[object, ...]:
    """Freeze the exact animation documents one Export plan needs.

    A manifest for a sticker must be resolved before the job starts: a missing,
    replaced or unsupported document blocks the plan instead of silently
    rendering a different sticker (or nothing) in the output.
    """

    from movix.media.animation import animation_resource_resolution

    frozen: dict[str, object] = {}
    for layer in layers:
        resource = getattr(layer, "animation_resource", None)
        if resource is None:
            continue
        if resource.id in frozen:
            continue
        resolution = animation_resource_resolution(resource)
        if not resolution.is_resolved:
            raise _export_plan_error(
                ExportPlanErrorCode.ANIMATION_RESOURCE_UNAVAILABLE,
                "Export requires every animation sticker document to be "
                "available and unchanged",
                entity_id=resource.id,
                details={
                    "reason": resolution.code,
                    "resource_id": resource.id,
                    "message": resolution.message,
                },
            )
        frozen[resource.id] = resolution
    return tuple(frozen[key] for key in sorted(frozen))


def _program_render_segment(
    segment: ProgramSegment,
    dependencies: dict[object, ProgramSourceDependency],
    lut_library: LutLibrary | None = None,
) -> RenderSegment:
    timeline_range = segment.timeline_range
    video_layers: list[VideoRenderSource] = []
    transition_groups: dict[str, int] = {}
    for video_span in segment.video_layers:
        video_dependency = dependencies[video_span.source]
        video_target = video_dependency.semantic_media_target
        if not isinstance(video_target, LocalSemanticMediaTarget):
            raise _export_plan_error(
                ExportPlanErrorCode.INVALID_PROJECT,
                "Export Program contains a non-local media target",
                entity_id=video_span.source.asset_id,
            )
        video_layers.append(
            VideoRenderSource(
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
                transform=video_span.transform,
                opacity=video_span.opacity,
                blend_mode=video_span.blend_mode,
                effects=video_span.effects,
                color=video_span.color,
                lut=_resolved_segment_lut(video_span.lut, lut_library),
                color_interpretation=(
                    video_dependency.color_interpretation
                ),
                transition_group=(
                    None
                    if video_span.transition_id is None
                    else transition_groups.setdefault(
                        video_span.transition_id, len(transition_groups)
                    )
                ),
                mix_weight=video_span.mix_weight,
                fade_color=video_span.fade_color,
                speed=video_span.speed,
                hold=video_span.hold,
            )
        )

    audio_contributions: list[AudioRenderSource] = []
    for audio_span in segment.audio_contributions:
        if not isinstance(audio_span, ProgramAudioSpan):
            raise TypeError("Program segment audio has an unsupported value")
        audio_dependency = dependencies[audio_span.source]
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
                speed=audio_span.speed,
            )
            if audio_dependency.declared_sample_rate is not None
            else None
        )
        audio_contributions.append(
            AudioRenderSource(
                level_db=audio_span.level_db,
                channels=audio_span.channels,
                fade=audio_span.fade,
                effects=audio_span.effects,
                track_id=audio_span.track_id,
                clip_id=audio_span.clip_id,
                asset_id=audio_span.source.asset_id,
                stream_id=audio_span.source.stream_id,
                media_target=audio_target,
                binding=audio_dependency.binding,
                presentation_offset=audio_dependency.presentation_offset,
                source_range=audio_span.source_range,
                declared_sample_rate=audio_dependency.declared_sample_rate,
                source_sample_window=sample_window,
                speed=audio_span.speed,
            )
        )
    return RenderSegment(
        timeline_range=timeline_range,
        video_layers=tuple(video_layers),
        audio_contributions=tuple(audio_contributions),
        audio_output_window=_audio_output_window(timeline_range),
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
    program_time = plan.program_start + timeline_time
    segment_index, segment = _segment_at(plan, timeline_time)
    caption_layer = _caption_at(plan, program_time)
    graphics_layers = _graphics_at(plan, program_time)
    if not segment.video_layers:
        return ExportVideoFrameTarget(
            frame_index=frame_index,
            timeline_time=timeline_time,
            segment_index=segment_index,
            kind=ExportVideoFrameKind.BLACK,
            caption_layer=caption_layer,
            graphics_layers=graphics_layers,
        )

    layer_targets = tuple(
        _layer_frame_target(source, segment, timeline_time)
        for source in segment.video_layers
    )
    return ExportVideoFrameTarget(
        frame_index=frame_index,
        timeline_time=timeline_time,
        segment_index=segment_index,
        kind=ExportVideoFrameKind.CONTENT,
        layer_targets=layer_targets,
        caption_layer=caption_layer,
        graphics_layers=graphics_layers,
    )


def _graphics_at(
    plan: ExportPlan,
    timeline_time: Time,
) -> tuple[ProgramGraphicsLayer, ...]:
    """Return the frozen Title/Graphics objects visible at one frame time."""

    return tuple(
        layer
        for layer in plan.graphics_layers
        if layer.timeline_range.contains(timeline_time)
    )


def _caption_at(
    plan: ExportPlan,
    timeline_time: Time,
) -> ProgramCaptionLayer | None:
    """Return the frozen main-Track cue visible at one output frame time."""

    for caption in plan.caption_layers:
        if caption.timeline_range.contains(timeline_time):
            return caption
    return None


def _layer_frame_target(
    source: VideoRenderSource,
    segment: RenderSegment,
    timeline_time: Time,
) -> ExportLayerFrameTarget:
    """Map one output frame onto the exact source time it consumes.

    A source whose cadence is not proven (a provisional Asset) has no source
    frame grid to conform to. The plan therefore keeps the exact source time and
    leaves ``source_frame`` unknown; the single backend resolves the frame that
    owns that presentation time from real PTS. Conforming to a frame index
    happens only on proven cadence, so the header declaration is never treated
    as a cadence proof.
    """

    if source.hold:
        source_time = source.source_range.start
    else:
        source_time = source.source_range.start + Time.seconds(
            (timeline_time - segment.timeline_range.start).to_fraction()
            * source.speed
        )
    mapped = source.hold or source.speed != 1
    if source.frame_rate is None:
        sample_time = source_time
        source_frame = None
    elif source.conform is ConformPolicy.NONE and not mapped:
        sample_time = source_time
        source_frame = _aligned_source_frame(source, source_time)
    elif (
        source.conform is ConformPolicy.NEAREST_FRAME or mapped
    ):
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
    return ExportLayerFrameTarget(
        source=source,
        source_time=source_time,
        sample_time=sample_time,
        source_frame=source_frame,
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


def _resolved_segment_lut(
    reference: object,
    lut_library: LutLibrary | None,
):
    """Resolve one Program layer's creative LUT for the frozen plan."""

    if reference is None or reference.intensity == 0:
        # Zero intensity is the documented identity: the Clip renders the
        # pre-LUT raster, so no LUT content has to be read for this job.
        return None
    try:
        return resolve_creative_lut(reference, lut_library)
    except LutResourceError as error:
        raise _export_plan_error(
            ExportPlanErrorCode.LUT_UNAVAILABLE,
            "Creative LUT content is not available for this Clip",
            entity_id=getattr(reference, "lut_id", None),
        ) from None


def _source_revision_requests(
    segments: tuple[RenderSegment, ...],
) -> tuple[SourceRevisionRequest, ...]:
    requirements: dict[
        LocalSemanticMediaTarget,
        dict[tuple[str, str, StreamKind], SourceStreamRequirement],
    ] = {}
    for segment in segments:
        sources = segment.video_layers + tuple(segment.audio_contributions)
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
