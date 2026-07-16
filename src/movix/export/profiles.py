from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class EncoderProfileFamilyId(str, Enum):
    STANDARD_H264_SDR = "movix.standard-h264-sdr"


class SourceColorPolicy(str, Enum):
    REQUIRE_DECLARED_SUPPORTED_SDR = "require_declared_supported_sdr"
    ASSUME_UNSPECIFIED_HD_BT709_LIMITED = (
        "assume_unspecified_hd_bt709_limited"
    )


class ProviderId(str, Enum):
    LIBX264 = "ffmpeg.libx264"
    H264_MF = "ffmpeg.h264_mf"


class RateControlMode(str, Enum):
    CRF = "crf"
    QUALITY_VBR = "quality_vbr"


class H264LevelPolicy(str, Enum):
    EXPLICIT = "explicit"
    DERIVE_AND_VALIDATE = "derive_and_validate"


class SceneCutPolicy(str, Enum):
    DISABLED = "disabled"
    DERIVE_AND_VALIDATE = "derive_and_validate"


class MetadataPolicy(str, Enum):
    MINIMAL_DETERMINISTIC = "minimal_deterministic"


class TimestampOriginPolicy(str, Enum):
    ZERO = "zero"


class NegativeTimestampPolicy(str, Enum):
    DISALLOW_VISIBLE_NEGATIVE = "disallow_visible_negative"


class StreamTimeBasePolicy(str, Enum):
    DERIVE_AND_VALIDATE = "derive_and_validate"


@dataclass(frozen=True, slots=True)
class EncoderProfileFamily:
    profile_family: EncoderProfileFamilyId
    profile_revision: int
    source_color_policy: SourceColorPolicy

    def __post_init__(self) -> None:
        if not isinstance(self.profile_family, EncoderProfileFamilyId):
            raise TypeError("profile_family must be an EncoderProfileFamilyId")
        if (
            isinstance(self.profile_revision, bool)
            or not isinstance(self.profile_revision, int)
            or self.profile_revision <= 0
        ):
            raise ValueError("profile_revision must be a positive integer")
        if not isinstance(self.source_color_policy, SourceColorPolicy):
            raise TypeError("source_color_policy must be a SourceColorPolicy")


@dataclass(frozen=True, slots=True)
class ProviderVariant:
    provider_id: ProviderId
    provider_revision: int
    video_encoder_name: str
    encoder_input_pixel_format: str
    rate_control_mode: RateControlMode
    quality_value: int
    encoder_preset: str | None
    gop_seconds: int
    max_b_frames: int
    h264_profile: str
    h264_level_policy: H264LevelPolicy
    h264_level: str | None
    scene_cut_policy: SceneCutPolicy
    audio_encoder_name: str
    encoder_input_sample_format: str
    audio_bitrate: int
    muxer_name: str
    faststart: bool
    stream_time_base_policy: StreamTimeBasePolicy
    timestamp_origin_policy: TimestampOriginPolicy
    negative_timestamp_policy: NegativeTimestampPolicy
    metadata_policy: MetadataPolicy
    hardware_encoding: bool | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.provider_id, ProviderId):
            raise TypeError("provider_id must be a ProviderId")
        for field, value in (
            ("provider_revision", self.provider_revision),
            ("quality_value", self.quality_value),
            ("gop_seconds", self.gop_seconds),
            ("audio_bitrate", self.audio_bitrate),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field} must be a positive integer")
        if (
            isinstance(self.max_b_frames, bool)
            or not isinstance(self.max_b_frames, int)
            or self.max_b_frames < 0
        ):
            raise ValueError("max_b_frames must be non-negative")
        for field, value in (
            ("video_encoder_name", self.video_encoder_name),
            ("encoder_input_pixel_format", self.encoder_input_pixel_format),
            ("h264_profile", self.h264_profile),
            ("audio_encoder_name", self.audio_encoder_name),
            ("encoder_input_sample_format", self.encoder_input_sample_format),
            ("muxer_name", self.muxer_name),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field} must be non-empty")
        if self.encoder_preset is not None and not self.encoder_preset:
            raise ValueError("encoder_preset must be non-empty or None")
        if self.h264_level_policy is H264LevelPolicy.EXPLICIT:
            if self.h264_level is None:
                raise ValueError("explicit H.264 level policy requires a level")
        elif self.h264_level is not None:
            raise ValueError("derived H.264 level policy must not contain a level")
        if not isinstance(self.faststart, bool):
            raise TypeError("faststart must be bool")
        if self.hardware_encoding is not None and not isinstance(
            self.hardware_encoding, bool
        ):
            raise TypeError("hardware_encoding must be bool or None")


STANDARD_H264_SDR_V1 = EncoderProfileFamily(
    profile_family=EncoderProfileFamilyId.STANDARD_H264_SDR,
    profile_revision=1,
    source_color_policy=SourceColorPolicy.REQUIRE_DECLARED_SUPPORTED_SDR,
)

STANDARD_H264_SDR_V2 = EncoderProfileFamily(
    profile_family=EncoderProfileFamilyId.STANDARD_H264_SDR,
    profile_revision=2,
    source_color_policy=SourceColorPolicy.ASSUME_UNSPECIFIED_HD_BT709_LIMITED,
)

LIBX264_REFERENCE_V1 = ProviderVariant(
    provider_id=ProviderId.LIBX264,
    provider_revision=1,
    video_encoder_name="libx264",
    encoder_input_pixel_format="yuv420p",
    rate_control_mode=RateControlMode.CRF,
    quality_value=20,
    encoder_preset="fast",
    gop_seconds=2,
    max_b_frames=2,
    h264_profile="high",
    h264_level_policy=H264LevelPolicy.EXPLICIT,
    h264_level="4.2",
    scene_cut_policy=SceneCutPolicy.DISABLED,
    audio_encoder_name="aac",
    encoder_input_sample_format="fltp",
    audio_bitrate=128_000,
    muxer_name="mp4",
    faststart=True,
    stream_time_base_policy=StreamTimeBasePolicy.DERIVE_AND_VALIDATE,
    timestamp_origin_policy=TimestampOriginPolicy.ZERO,
    negative_timestamp_policy=NegativeTimestampPolicy.DISALLOW_VISIBLE_NEGATIVE,
    metadata_policy=MetadataPolicy.MINIMAL_DETERMINISTIC,
)

H264_MF_SOFTWARE_CANDIDATE_V1 = ProviderVariant(
    provider_id=ProviderId.H264_MF,
    provider_revision=1,
    video_encoder_name="h264_mf",
    encoder_input_pixel_format="nv12",
    rate_control_mode=RateControlMode.QUALITY_VBR,
    quality_value=70,
    encoder_preset=None,
    gop_seconds=2,
    max_b_frames=0,
    h264_profile="high",
    h264_level_policy=H264LevelPolicy.DERIVE_AND_VALIDATE,
    h264_level=None,
    scene_cut_policy=SceneCutPolicy.DERIVE_AND_VALIDATE,
    audio_encoder_name="aac",
    encoder_input_sample_format="fltp",
    audio_bitrate=128_000,
    muxer_name="mp4",
    faststart=True,
    stream_time_base_policy=StreamTimeBasePolicy.DERIVE_AND_VALIDATE,
    timestamp_origin_policy=TimestampOriginPolicy.ZERO,
    negative_timestamp_policy=NegativeTimestampPolicy.DISALLOW_VISIBLE_NEGATIVE,
    metadata_policy=MetadataPolicy.MINIMAL_DETERMINISTIC,
    hardware_encoding=False,
)


__all__ = [
    "EncoderProfileFamily",
    "EncoderProfileFamilyId",
    "H264LevelPolicy",
    "H264_MF_SOFTWARE_CANDIDATE_V1",
    "LIBX264_REFERENCE_V1",
    "MetadataPolicy",
    "NegativeTimestampPolicy",
    "ProviderId",
    "ProviderVariant",
    "RateControlMode",
    "STANDARD_H264_SDR_V1",
    "STANDARD_H264_SDR_V2",
    "SceneCutPolicy",
    "SourceColorPolicy",
    "StreamTimeBasePolicy",
    "TimestampOriginPolicy",
]
