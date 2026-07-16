from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import FrameRate

from .errors import ExportBackendErrorCode, ExportPhase, _export_backend_error
from .models import ExportPlan, OutputColorContract
from .profiles import (
    EncoderProfileFamily,
    EncoderProfileFamilyId,
    H264LevelPolicy,
    MetadataPolicy,
    NegativeTimestampPolicy,
    ProviderVariant,
    RateControlMode,
    SceneCutPolicy,
    SourceColorPolicy,
    StreamTimeBasePolicy,
    TimestampOriginPolicy,
)


class ColorConversionPolicy(str, Enum):
    EXPLICIT_BT709_LIMITED = "explicit_bt709_limited"


@dataclass(frozen=True, slots=True)
class ResolvedEncodingSpec:
    profile_family: EncoderProfileFamilyId
    profile_revision: int
    provider_id: str
    provider_revision: int
    video_encoder_name: str
    width: int
    height: int
    frame_rate: FrameRate
    video_time_base: Fraction
    encoder_input_pixel_format: str
    output_color_contract: OutputColorContract
    source_color_policy: SourceColorPolicy
    color_conversion_policy: ColorConversionPolicy
    rate_control_mode: RateControlMode
    quality_value: int
    encoder_preset: str | None
    gop_size: int
    max_b_frames: int
    h264_profile: str
    h264_level_policy: H264LevelPolicy
    h264_level: str | None
    scene_cut_policy: SceneCutPolicy
    audio_encoder_name: str
    audio_codec_profile: str
    audio_sample_rate: int
    audio_channel_layout: str
    encoder_input_sample_format: str
    audio_bitrate: int
    muxer_name: str
    faststart: bool
    stream_time_base_policy: StreamTimeBasePolicy
    timestamp_origin_policy: TimestampOriginPolicy
    negative_timestamp_policy: NegativeTimestampPolicy
    metadata_policy: MetadataPolicy
    hardware_encoding: bool | None

    def __post_init__(self) -> None:
        if not isinstance(self.video_time_base, Fraction) or self.video_time_base <= 0:
            raise ValueError("video_time_base must be a positive Fraction")
        if self.gop_size <= 0:
            raise ValueError("gop_size must be positive")


@dataclass(frozen=True, slots=True)
class CapabilityIssue:
    field: str
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class CapabilityReport:
    spec: ResolvedEncodingSpec
    supported: bool
    issues: tuple[CapabilityIssue, ...] = ()
    provider_identity: str | None = None
    ffmpeg_version: str | None = None
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        issues = tuple(self.issues)
        if any(not isinstance(issue, CapabilityIssue) for issue in issues):
            raise TypeError("CapabilityReport issues must contain CapabilityIssue")
        if self.supported == bool(issues):
            raise ValueError("supported reports have no issues; unsupported reports do")
        diagnostics = tuple(self.diagnostics)
        if any(not isinstance(value, str) for value in diagnostics):
            raise TypeError("CapabilityReport diagnostics must contain strings")
        object.__setattr__(self, "issues", issues)
        object.__setattr__(self, "diagnostics", diagnostics)


@dataclass(frozen=True, slots=True)
class ExecutionPolicy:
    worker_count: int = 1
    queue_depth: int = 2
    audio_block_frames: int = 4_800
    temporary_directory: str | None = None

    def __post_init__(self) -> None:
        for field, value in (
            ("worker_count", self.worker_count),
            ("queue_depth", self.queue_depth),
            ("audio_block_frames", self.audio_block_frames),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field} must be a positive integer")
        if self.temporary_directory is not None and not self.temporary_directory:
            raise ValueError("temporary_directory must be non-empty or None")


def resolve_encoding_spec(
    plan: ExportPlan,
    family: EncoderProfileFamily,
    variant: ProviderVariant,
) -> ResolvedEncodingSpec:
    if not isinstance(plan, ExportPlan):
        raise TypeError("plan must be an ExportPlan")
    if not isinstance(family, EncoderProfileFamily):
        raise TypeError("family must be an EncoderProfileFamily")
    if not isinstance(variant, ProviderVariant):
        raise TypeError("variant must be a ProviderVariant")
    if (
        family.profile_family is not EncoderProfileFamilyId.STANDARD_H264_SDR
        or (family.profile_revision, family.source_color_policy)
        not in {
            (1, SourceColorPolicy.REQUIRE_DECLARED_SUPPORTED_SDR),
            (2, SourceColorPolicy.ASSUME_UNSPECIFIED_HD_BT709_LIMITED),
        }
    ):
        raise _export_backend_error(
            ExportBackendErrorCode.PROFILE_NOT_FOUND,
            "Encoder profile family is not built into this Movix version",
            ExportPhase.RESOLVE,
            details={"profile_family": family.profile_family.value},
        )
    if plan.preset.container != "mp4" or plan.preset.video_codec != "h264":
        raise _export_backend_error(
            ExportBackendErrorCode.PROVIDER_UNSUPPORTED_PLAN,
            "The selected provider variant does not support the ExportPlan envelope",
            ExportPhase.RESOLVE,
        )
    rate = Fraction(
        plan.preset.video.frame_rate.numerator,
        plan.preset.video.frame_rate.denominator,
    )
    gop_size = _ceil_fraction(rate * variant.gop_seconds)
    return ResolvedEncodingSpec(
        profile_family=family.profile_family,
        profile_revision=family.profile_revision,
        provider_id=variant.provider_id.value,
        provider_revision=variant.provider_revision,
        video_encoder_name=variant.video_encoder_name,
        width=plan.preset.video.width,
        height=plan.preset.video.height,
        frame_rate=plan.preset.video.frame_rate,
        video_time_base=Fraction(
            plan.preset.video.frame_rate.denominator,
            plan.preset.video.frame_rate.numerator,
        ),
        encoder_input_pixel_format=variant.encoder_input_pixel_format,
        output_color_contract=plan.preset.video.output_color_contract,
        source_color_policy=family.source_color_policy,
        color_conversion_policy=ColorConversionPolicy.EXPLICIT_BT709_LIMITED,
        rate_control_mode=variant.rate_control_mode,
        quality_value=variant.quality_value,
        encoder_preset=variant.encoder_preset,
        gop_size=gop_size,
        max_b_frames=variant.max_b_frames,
        h264_profile=variant.h264_profile,
        h264_level_policy=variant.h264_level_policy,
        h264_level=variant.h264_level,
        scene_cut_policy=variant.scene_cut_policy,
        audio_encoder_name=variant.audio_encoder_name,
        audio_codec_profile="aac_low",
        audio_sample_rate=plan.preset.audio.sample_rate,
        audio_channel_layout="stereo",
        encoder_input_sample_format=variant.encoder_input_sample_format,
        audio_bitrate=variant.audio_bitrate,
        muxer_name=variant.muxer_name,
        faststart=variant.faststart,
        stream_time_base_policy=variant.stream_time_base_policy,
        timestamp_origin_policy=variant.timestamp_origin_policy,
        negative_timestamp_policy=variant.negative_timestamp_policy,
        metadata_policy=variant.metadata_policy,
        hardware_encoding=variant.hardware_encoding,
    )


def _ceil_fraction(value: Fraction) -> int:
    return -(-value.numerator // value.denominator)


__all__ = [
    "CapabilityIssue",
    "CapabilityReport",
    "ColorConversionPolicy",
    "ExecutionPolicy",
    "ResolvedEncodingSpec",
    "SourceColorPolicy",
    "resolve_encoding_spec",
]
