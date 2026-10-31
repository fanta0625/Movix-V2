from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import TypeAlias

from movix.core import (
    AudioElementEffects,
    AudioLimiter,
    AudioFadeEnvelope,
    ClipBlendMode,
    ClipColorAdjustments,
    ClipEffect,
    ClipTransform,
    ConformPolicy,
    ContainerStreamBinding,
    EntityId,
    FrameRate,
    LocalSemanticMediaTarget,
    StreamKind,
    Time,
    TimeRange,
    TransitionColor,
    VideoColorInterpretation,
    VideoDisplayTransform,
    VideoFrameRateMode,
)
from movix.media import (
    AudioSampleWindow,
    ResolvedCreativeLut,
    audio_sample_index_at_or_after,
)
from movix.media.animation import AnimationResourceResolution
from movix.program import ProgramCaptionLayer, ProgramGraphicsLayer

from .errors import ExportPlanErrorCode, _export_plan_error


EXPORT_PLAN_VERSION = "movix.export_plan.v0.1"
EXPORT_AUDIO_SAMPLE_RATE = 48_000


class ExportPresetId(str, Enum):
    LANDSCAPE_1080P_V0_1 = "movix.mp4.h264_aac.landscape_1080p.v0_1"
    PORTRAIT_1080P_V0_1 = "movix.mp4.h264_aac.portrait_1080p.v0_1"


class ExportDynamicRange(str, Enum):
    SDR = "sdr"


class ExportColorPrimaries(str, Enum):
    BT709 = "bt709"


class ExportColorTransfer(str, Enum):
    BT709 = "bt709"


class ExportColorMatrix(str, Enum):
    BT709 = "bt709"


class ExportColorRange(str, Enum):
    LIMITED = "limited"


class ExportChromaSubsampling(str, Enum):
    YUV420 = "4:2:0"


@dataclass(frozen=True, slots=True)
class OutputColorContract:
    dynamic_range: ExportDynamicRange = ExportDynamicRange.SDR
    primaries: ExportColorPrimaries = ExportColorPrimaries.BT709
    transfer: ExportColorTransfer = ExportColorTransfer.BT709
    matrix: ExportColorMatrix = ExportColorMatrix.BT709
    range: ExportColorRange = ExportColorRange.LIMITED
    sample_aspect_ratio_numerator: int = 1
    sample_aspect_ratio_denominator: int = 1
    bit_depth: int = 8
    chroma_subsampling: ExportChromaSubsampling = ExportChromaSubsampling.YUV420

    def __post_init__(self) -> None:
        if (
            self.dynamic_range is not ExportDynamicRange.SDR
            or self.primaries is not ExportColorPrimaries.BT709
            or self.transfer is not ExportColorTransfer.BT709
            or self.matrix is not ExportColorMatrix.BT709
            or self.range is not ExportColorRange.LIMITED
            or self.sample_aspect_ratio_numerator != 1
            or self.sample_aspect_ratio_denominator != 1
            or self.bit_depth != 8
            or self.chroma_subsampling is not ExportChromaSubsampling.YUV420
        ):
            raise ValueError(
                "OutputColorContract v0.1 must be SDR BT.709 limited, "
                "square-pixel, 8-bit 4:2:0"
            )


class ExportVideoFrameKind(str, Enum):
    CONTENT = "content"
    BLACK = "black"


@dataclass(frozen=True, slots=True)
class ExportVideoSpec:
    width: int
    height: int
    frame_rate: FrameRate
    pixel_format: str = "yuv420p"
    output_color_contract: OutputColorContract = OutputColorContract()

    def __post_init__(self) -> None:
        for field, value in (("width", self.width), ("height", self.height)):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value <= 0
                or value % 2 != 0
            ):
                raise ValueError(f"ExportVideoSpec {field} must be a positive even integer")
        if not isinstance(self.frame_rate, FrameRate):
            raise TypeError("ExportVideoSpec frame_rate must be a FrameRate")
        if not isinstance(self.pixel_format, str) or not self.pixel_format:
            raise ValueError("ExportVideoSpec pixel_format must be non-empty")
        if not isinstance(self.output_color_contract, OutputColorContract):
            raise TypeError(
                "ExportVideoSpec output_color_contract must be an "
                "OutputColorContract"
            )


@dataclass(frozen=True, slots=True)
class ExportAudioSpec:
    sample_rate: int = EXPORT_AUDIO_SAMPLE_RATE
    channel_count: int = 2

    def __post_init__(self) -> None:
        if self.sample_rate != EXPORT_AUDIO_SAMPLE_RATE or self.channel_count != 2:
            raise ValueError("ExportAudioSpec v0.1 must be 48 kHz stereo")


@dataclass(frozen=True, slots=True)
class ExportPreset:
    id: ExportPresetId
    container: str
    video_codec: str
    audio_codec: str
    video: ExportVideoSpec
    audio: ExportAudioSpec

    def __post_init__(self) -> None:
        if not isinstance(self.id, ExportPresetId):
            raise TypeError("ExportPreset id must be an ExportPresetId")
        for field, value in (
            ("container", self.container),
            ("video_codec", self.video_codec),
            ("audio_codec", self.audio_codec),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"ExportPreset {field} must be non-empty")
        if not isinstance(self.video, ExportVideoSpec) or not isinstance(
            self.audio,
            ExportAudioSpec,
        ):
            raise TypeError("ExportPreset specs must use export spec value types")


@dataclass(frozen=True, slots=True)
class VideoRenderSource:
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    media_target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding | None
    presentation_offset: Time
    source_range: TimeRange
    conform: ConformPolicy
    frame_rate: FrameRate | None
    frame_rate_mode: VideoFrameRateMode
    stream_duration: Time | None
    display_transform: VideoDisplayTransform
    transform: ClipTransform = ClipTransform()
    opacity: Fraction = Fraction(1)
    blend_mode: ClipBlendMode = ClipBlendMode.NORMAL
    effects: tuple[ClipEffect, ...] = ()
    color: ClipColorAdjustments = ClipColorAdjustments()
    lut: ResolvedCreativeLut | None = None
    transition_group: int | None = None
    mix_weight: Fraction = Fraction(1)
    fade_color: TransitionColor | None = None
    color_interpretation: VideoColorInterpretation | None = None
    speed: Fraction = Fraction(1)
    hold: bool = False

    def __post_init__(self) -> None:
        if self.color_interpretation is not None:
            if not isinstance(
                self.color_interpretation, VideoColorInterpretation
            ):
                raise TypeError(
                    "color_interpretation must be a "
                    "VideoColorInterpretation or None"
                )
            if (
                self.color_interpretation.asset_id != self.asset_id
                or self.color_interpretation.stream_id != self.stream_id
            ):
                raise ValueError(
                    "color_interpretation must bind the exact render source"
                )
        if not isinstance(self.effects, tuple) or any(
            not isinstance(effect, ClipEffect) or not effect.enabled
            for effect in self.effects
        ):
            raise TypeError(
                "VideoRenderSource effects must be a tuple of enabled "
                "ClipEffect values"
            )
        if not isinstance(self.color, ClipColorAdjustments):
            raise TypeError(
                "VideoRenderSource color must be a ClipColorAdjustments"
            )
        if self.lut is not None and not isinstance(
            self.lut, ResolvedCreativeLut
        ):
            raise TypeError(
                "VideoRenderSource lut must be a ResolvedCreativeLut or None"
            )
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("VideoRenderSource transform must be a ClipTransform")
        if not isinstance(self.opacity, Fraction) or not 0 <= self.opacity <= 1:
            raise ValueError("VideoRenderSource opacity must be a Fraction in [0, 1]")
        if not isinstance(self.blend_mode, ClipBlendMode):
            raise TypeError("VideoRenderSource blend_mode must be a ClipBlendMode")
        if self.transition_group is not None and (
            isinstance(self.transition_group, bool)
            or not isinstance(self.transition_group, int)
            or self.transition_group < 0
        ):
            raise ValueError(
                "VideoRenderSource transition_group must be a non-negative "
                "integer or None"
            )
        if (
            not isinstance(self.mix_weight, Fraction)
            or isinstance(self.mix_weight, bool)
            or not 0 <= self.mix_weight <= 1
        ):
            raise ValueError(
                "VideoRenderSource mix_weight must be a Fraction in [0, 1]"
            )
        if self.fade_color is not None and not isinstance(
            self.fade_color, TransitionColor
        ):
            raise TypeError(
                "VideoRenderSource fade_color must be a TransitionColor or None"
            )
        if self.transition_group is None and (
            self.mix_weight != Fraction(1) or self.fade_color is not None
        ):
            raise ValueError(
                "transition parameters require a transition_group"
            )


@dataclass(frozen=True, slots=True)
class AudioRenderSource:
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    media_target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding | None
    presentation_offset: Time
    source_range: TimeRange
    declared_sample_rate: int | None
    source_sample_window: AudioSampleWindow | None
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    speed: Fraction = Fraction(1)
    effects: AudioElementEffects | None = None


@dataclass(frozen=True, slots=True)
class AudioOutputWindow:
    timeline_range: TimeRange
    sample_rate: int
    start_frame: int
    end_frame: int

    def __post_init__(self) -> None:
        expected_start = audio_sample_index_at_or_after(
            self.timeline_range.start,
            self.sample_rate,
        )
        expected_end = audio_sample_index_at_or_after(
            self.timeline_range.end,
            self.sample_rate,
        )
        if self.start_frame != expected_start or self.end_frame != expected_end:
            raise _export_plan_error(
                ExportPlanErrorCode.INVALID_PROJECT,
                "Audio output window must use the canonical absolute ceil grid",
                details={
                    "actual_start": self.start_frame,
                    "actual_end": self.end_frame,
                    "expected_start": expected_start,
                    "expected_end": expected_end,
                },
            )

    @property
    def frame_count(self) -> int:
        return self.end_frame - self.start_frame


@dataclass(frozen=True, slots=True)
class RenderSegment:
    timeline_range: TimeRange
    video_layers: tuple[VideoRenderSource, ...]
    audio_contributions: tuple[AudioRenderSource, ...]
    audio_output_window: AudioOutputWindow

    def __post_init__(self) -> None:
        if self.audio_output_window.timeline_range != self.timeline_range:
            raise ValueError("RenderSegment audio window must match timeline_range")
        if not isinstance(self.video_layers, tuple):
            raise TypeError("RenderSegment video_layers must be a tuple")
        if any(
            not isinstance(value, VideoRenderSource)
            for value in self.video_layers
        ):
            raise ValueError(
                "RenderSegment video_layers must contain VideoRenderSource values"
            )
        if not isinstance(self.audio_contributions, tuple):
            raise TypeError("RenderSegment audio_contributions must be a tuple")
        if any(
            not isinstance(value, AudioRenderSource)
            for value in self.audio_contributions
        ):
            raise ValueError(
                "RenderSegment audio_contributions must contain AudioRenderSource values"
            )

    @property
    def has_video(self) -> bool:
        return bool(self.video_layers)

    def source_time_for_output_frame(
        self,
        output_frame: int,
        contribution_index: int | None = None,
    ) -> Time:
        if not self.audio_contributions:
            raise _export_plan_error(
                ExportPlanErrorCode.AUDIO_FRAME_OUT_OF_RANGE,
                "A silence segment has no source time",
                details={"output_frame": output_frame},
            )
        if contribution_index is None:
            if len(self.audio_contributions) != 1:
                raise _export_plan_error(
                    ExportPlanErrorCode.INVALID_PROJECT,
                    "Multiple audio contributions require an explicit index",
                    details={
                        "contribution_count": len(self.audio_contributions),
                    },
                )
            contribution_index = 0
        if (
            isinstance(contribution_index, bool)
            or not isinstance(contribution_index, int)
            or not 0 <= contribution_index < len(self.audio_contributions)
        ):
            raise _export_plan_error(
                ExportPlanErrorCode.INVALID_PROJECT,
                "Audio contribution index is outside the RenderSegment",
                details={
                    "contribution_index": contribution_index,
                    "contribution_count": len(self.audio_contributions),
                },
            )
        if (
            isinstance(output_frame, bool)
            or not isinstance(output_frame, int)
            or not self.audio_output_window.start_frame
            <= output_frame
            < self.audio_output_window.end_frame
        ):
            raise _export_plan_error(
                ExportPlanErrorCode.AUDIO_FRAME_OUT_OF_RANGE,
                "Output audio frame is outside the RenderSegment",
                details={
                    "output_frame": output_frame,
                    "start_frame": self.audio_output_window.start_frame,
                    "end_frame": self.audio_output_window.end_frame,
                },
        )
        timeline_time = Time(output_frame, self.audio_output_window.sample_rate)
        source = self.audio_contributions[contribution_index]
        return source.source_range.start + Time.seconds(
            (timeline_time - self.timeline_range.start).to_fraction()
            * source.speed
        )


@dataclass(frozen=True, slots=True)
class ExportLayerFrameTarget:
    """One ordered layer's exact decode target within an output frame."""

    source: VideoRenderSource
    source_time: Time
    sample_time: Time
    source_frame: int | None

    def __post_init__(self) -> None:
        if not isinstance(self.source, VideoRenderSource):
            raise TypeError("ExportLayerFrameTarget source must be a VideoRenderSource")
        if not isinstance(self.source_time, Time) or not isinstance(self.sample_time, Time):
            raise TypeError("ExportLayerFrameTarget times must be Time")
        if self.source_frame is not None and (
            isinstance(self.source_frame, bool) or not isinstance(self.source_frame, int)
        ):
            raise TypeError("ExportLayerFrameTarget source_frame must be an int or None")


@dataclass(frozen=True, slots=True)
class ExportVideoFrameTarget:
    frame_index: int
    timeline_time: Time
    segment_index: int
    kind: ExportVideoFrameKind
    layer_targets: tuple[ExportLayerFrameTarget, ...] = ()
    caption_layer: ProgramCaptionLayer | None = None
    graphics_layers: tuple[ProgramGraphicsLayer, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.layer_targets, tuple):
            raise TypeError("ExportVideoFrameTarget layer_targets must be a tuple")
        if any(
            not isinstance(value, ExportLayerFrameTarget)
            for value in self.layer_targets
        ):
            raise ValueError(
                "ExportVideoFrameTarget layer_targets must contain "
                "ExportLayerFrameTarget values"
            )
        if self.kind is ExportVideoFrameKind.BLACK and self.layer_targets:
            raise ValueError("A black ExportVideoFrameTarget cannot have layers")
        if self.kind is ExportVideoFrameKind.CONTENT and not self.layer_targets:
            raise ValueError("A content ExportVideoFrameTarget requires layers")
        if self.caption_layer is not None and not isinstance(
            self.caption_layer, ProgramCaptionLayer
        ):
            raise TypeError(
                "ExportVideoFrameTarget caption_layer must be a "
                "ProgramCaptionLayer or None"
            )
        if not isinstance(self.graphics_layers, tuple) or any(
            not isinstance(value, ProgramGraphicsLayer)
            for value in self.graphics_layers
        ):
            raise TypeError(
                "ExportVideoFrameTarget graphics_layers must contain "
                "ProgramGraphicsLayer values"
            )


@dataclass(frozen=True, slots=True)
class SourceStreamRequirement:
    asset_id: EntityId
    core_stream_id: EntityId
    kind: StreamKind
    binding: ContainerStreamBinding | None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, StreamKind):
            raise TypeError("SourceStreamRequirement kind must be a StreamKind")
        if self.binding is not None and self.binding.kind is not self.kind:
            raise ValueError("Source stream binding kind must match requirement kind")


@dataclass(frozen=True, slots=True)
class SourceRevisionRequest:
    media_target: LocalSemanticMediaTarget
    streams: tuple[SourceStreamRequirement, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.media_target, LocalSemanticMediaTarget):
            raise TypeError(
                "SourceRevisionRequest media_target must be local"
            )
        streams = tuple(self.streams)
        if not streams or any(
            not isinstance(stream, SourceStreamRequirement) for stream in streams
        ):
            raise TypeError(
                "SourceRevisionRequest streams must contain source requirements"
            )
        identities = tuple(
            (stream.asset_id, stream.core_stream_id) for stream in streams
        )
        if len(set(identities)) != len(identities):
            raise ValueError(
                "SourceRevisionRequest selected stream identities must be unique"
            )
        object.__setattr__(self, "streams", streams)


@dataclass(frozen=True, slots=True)
class ObservedSourceStream:
    asset_id: EntityId
    core_stream_id: EntityId
    binding: ContainerStreamBinding
    time_base: Fraction
    first_presentation_time: Time
    duration: Time | None
    width: int | None = None
    height: int | None = None
    frame_rate_mode: VideoFrameRateMode | None = None
    frame_rate: FrameRate | None = None
    sample_rate: int | None = None

    def __post_init__(self) -> None:
        for field, value in (
            ("asset_id", self.asset_id),
            ("core_stream_id", self.core_stream_id),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"ObservedSourceStream {field} must be non-empty")
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("ObservedSourceStream binding must be bound")
        if not isinstance(self.time_base, Fraction) or self.time_base <= 0:
            raise ValueError("ObservedSourceStream time_base must be positive Fraction")
        if not isinstance(self.first_presentation_time, Time):
            raise TypeError("Observed source first presentation time must be Time")
        if self.duration is not None and not isinstance(self.duration, Time):
            raise TypeError("Observed source duration must be Time or None")
        for field, value in (("width", self.width), ("height", self.height)):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                raise ValueError(f"ObservedSourceStream {field} must be positive")
        if self.sample_rate is not None and (
            isinstance(self.sample_rate, bool)
            or not isinstance(self.sample_rate, int)
            or self.sample_rate <= 0
        ):
            raise ValueError("Observed source sample_rate must be positive")


@dataclass(frozen=True, slots=True)
class SourceMediaRevision:
    job_id: str
    media_target: LocalSemanticMediaTarget
    canonical_path: str
    file_identity: str | None
    size_bytes: int
    modified_time_ns: int
    observed_at_ns: int
    streams: tuple[ObservedSourceStream, ...]

    def __post_init__(self) -> None:
        for field, value in (
            ("job_id", self.job_id),
            ("canonical_path", self.canonical_path),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"SourceMediaRevision {field} must be non-empty")
        if not isinstance(self.media_target, LocalSemanticMediaTarget):
            raise TypeError("SourceMediaRevision media_target must be local")
        if self.file_identity is not None and not isinstance(
            self.file_identity,
            str,
        ):
            raise TypeError("SourceMediaRevision file_identity must be str or None")
        for field, value in (
            ("size_bytes", self.size_bytes),
            ("observed_at_ns", self.observed_at_ns),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"SourceMediaRevision {field} must be non-negative")
        if isinstance(self.modified_time_ns, bool) or not isinstance(
            self.modified_time_ns,
            int,
        ):
            raise TypeError("SourceMediaRevision modified_time_ns must be an integer")
        streams = tuple(self.streams)
        if not streams or any(
            not isinstance(stream, ObservedSourceStream) for stream in streams
        ):
            raise TypeError(
                "SourceMediaRevision streams must contain observed streams"
            )
        object.__setattr__(self, "streams", streams)


@dataclass(frozen=True, slots=True)
class SourceRevisionSignature:
    job_id: str
    media_target: LocalSemanticMediaTarget
    canonical_path: str
    file_identity: str | None
    size_bytes: int
    modified_time_ns: int
    streams: tuple[ObservedSourceStream, ...]


@dataclass(frozen=True, slots=True)
class ExportPlan:
    plan_version: str
    project_id: EntityId
    timeline_id: EntityId
    timeline_duration: Time
    encoded_duration: Time
    video_frame_count: int
    timeline_audio_frame_count: int
    audio_frame_count: int
    has_audio_stream: bool
    preset: ExportPreset
    segments: tuple[RenderSegment, ...]
    audio_padding_window: AudioOutputWindow | None
    source_revision_requests: tuple[SourceRevisionRequest, ...]
    caption_layers: tuple[ProgramCaptionLayer, ...] = ()
    graphics_layers: tuple[ProgramGraphicsLayer, ...] = ()
    animation_resolutions: tuple[AnimationResourceResolution, ...] = ()
    audio_limiter: AudioLimiter = AudioLimiter()
    program_start: Time = Time.zero()

    def __post_init__(self) -> None:
        if self.plan_version != EXPORT_PLAN_VERSION:
            raise ValueError("ExportPlan plan_version is not supported")
        if not isinstance(self.program_start, Time) or self.program_start < Time.zero():
            raise ValueError(
                "ExportPlan program_start must be a non-negative Time"
            )
        for field, value in (
            ("video_frame_count", self.video_frame_count),
            ("timeline_audio_frame_count", self.timeline_audio_frame_count),
            ("audio_frame_count", self.audio_frame_count),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"ExportPlan {field} must be non-negative")
        segments = tuple(self.segments)
        requests = tuple(self.source_revision_requests)
        if not segments or any(not isinstance(value, RenderSegment) for value in segments):
            raise TypeError("ExportPlan segments must contain RenderSegment values")
        if not requests or any(
            not isinstance(value, SourceRevisionRequest) for value in requests
        ):
            raise TypeError(
                "ExportPlan source_revision_requests must contain request values"
            )
        if not isinstance(self.audio_limiter, AudioLimiter):
            raise TypeError("ExportPlan audio_limiter must be an AudioLimiter")
        if not isinstance(self.caption_layers, tuple) or any(
            not isinstance(value, ProgramCaptionLayer)
            for value in self.caption_layers
        ):
            raise TypeError(
                "ExportPlan caption_layers must contain ProgramCaptionLayer "
                "values"
            )
        if not isinstance(self.graphics_layers, tuple) or any(
            not isinstance(value, ProgramGraphicsLayer)
            for value in self.graphics_layers
        ):
            raise TypeError(
                "ExportPlan graphics_layers must contain ProgramGraphicsLayer "
                "values"
            )
        resolutions = tuple(self.animation_resolutions)
        if any(
            not isinstance(value, AnimationResourceResolution)
            for value in resolutions
        ):
            raise TypeError(
                "ExportPlan animation_resolutions must contain "
                "AnimationResourceResolution values"
            )
        object.__setattr__(self, "segments", segments)
        object.__setattr__(self, "source_revision_requests", requests)
        object.__setattr__(self, "animation_resolutions", resolutions)


RenderSource: TypeAlias = VideoRenderSource | AudioRenderSource


__all__ = [
    "AnimationResourceResolution",
    "AudioOutputWindow",
    "AudioRenderSource",
    "EXPORT_AUDIO_SAMPLE_RATE",
    "EXPORT_PLAN_VERSION",
    "ExportAudioSpec",
    "ExportChromaSubsampling",
    "ExportColorMatrix",
    "ExportColorPrimaries",
    "ExportColorRange",
    "ExportColorTransfer",
    "ExportDynamicRange",
    "ExportLayerFrameTarget",
    "ExportPlan",
    "ExportPreset",
    "ExportPresetId",
    "ExportVideoFrameKind",
    "ExportVideoFrameTarget",
    "ExportVideoSpec",
    "ObservedSourceStream",
    "OutputColorContract",
    "RenderSegment",
    "RenderSource",
    "SourceMediaRevision",
    "SourceRevisionRequest",
    "SourceRevisionSignature",
    "SourceStreamRequirement",
    "VideoRenderSource",
]
