from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from fractions import Fraction

import pytest

from movix.core import FrameRate, Time
from movix.export import (
    AudioBlockDescriptor,
    ColorConversionPolicy,
    EncoderProfileFamilyId,
    ExportBackendError,
    ExportBackendErrorCode,
    ExportColorMatrix,
    ExportColorPrimaries,
    ExportColorRange,
    ExportColorTransfer,
    ExportDynamicRange,
    ExportPresetId,
    H264_MF_SOFTWARE_CANDIDATE_V1,
    LIBX264_REFERENCE_V1,
    ProviderId,
    RateControlMode,
    STANDARD_H264_SDR_V1,
    SceneCutPolicy,
    H264LevelPolicy,
    SourceColorObservation,
    SourceColorPolicy,
    VideoFrameDescriptor,
    build_export_plan,
    resolve_encoding_spec,
    validate_audio_block_partition,
    validate_source_color,
)

from .support import make_export_scenario


def _plan() -> object:
    rate = FrameRate(30_000, 1_001)
    scenario = make_export_scenario(
        edit_rate=rate,
        duration=Time.frames(60, rate),
    )
    return build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.PORTRAIT_1080P_V0_1,
    )


def _bt709_observation() -> SourceColorObservation:
    return SourceColorObservation(
        dynamic_range=ExportDynamicRange.SDR,
        primaries=ExportColorPrimaries.BT709,
        transfer=ExportColorTransfer.BT709,
        matrix=ExportColorMatrix.BT709,
        range=ExportColorRange.LIMITED,
        sample_aspect_ratio_numerator=1,
        sample_aspect_ratio_denominator=1,
        bit_depth=8,
        pixel_format="yuv420p",
    )


def test_resolved_libx264_spec_is_complete_deterministic_and_immutable() -> None:
    plan = _plan()
    first = resolve_encoding_spec(
        plan,
        STANDARD_H264_SDR_V1,
        LIBX264_REFERENCE_V1,
    )
    second = resolve_encoding_spec(
        plan,
        STANDARD_H264_SDR_V1,
        LIBX264_REFERENCE_V1,
    )

    assert first == second
    assert first.profile_family is EncoderProfileFamilyId.STANDARD_H264_SDR
    assert first.provider_id == ProviderId.LIBX264.value
    assert first.video_encoder_name == "libx264"
    assert first.video_time_base == Fraction(1_001, 30_000)
    assert first.gop_size == 60
    assert first.rate_control_mode is RateControlMode.CRF
    assert first.quality_value == 20
    assert first.encoder_preset == "fast"
    assert first.max_b_frames == 2
    assert first.h264_profile == "high"
    assert first.h264_level_policy is H264LevelPolicy.EXPLICIT
    assert first.h264_level == "4.2"
    assert first.scene_cut_policy is SceneCutPolicy.DISABLED
    assert first.encoder_input_pixel_format == "yuv420p"
    assert first.audio_encoder_name == "aac"
    assert first.audio_bitrate == 128_000
    assert first.source_color_policy is (
        SourceColorPolicy.REQUIRE_DECLARED_SUPPORTED_SDR
    )
    assert first.color_conversion_policy is (
        ColorConversionPolicy.EXPLICIT_BT709_LIMITED
    )
    with pytest.raises(FrozenInstanceError):
        first.gop_size = 30  # type: ignore[misc]


def test_provider_revision_changes_spec_without_changing_plan() -> None:
    plan = _plan()
    before = plan
    changed = replace(LIBX264_REFERENCE_V1, provider_revision=2, quality_value=21)

    baseline_spec = resolve_encoding_spec(
        plan,
        STANDARD_H264_SDR_V1,
        LIBX264_REFERENCE_V1,
    )
    changed_spec = resolve_encoding_spec(plan, STANDARD_H264_SDR_V1, changed)

    assert baseline_spec != changed_spec
    assert changed_spec.provider_revision == 2
    assert changed_spec.quality_value == 21
    assert plan is before
    assert not hasattr(plan, "provider_id")


def test_h264_mf_is_explicit_software_variant_not_fallback() -> None:
    spec = resolve_encoding_spec(
        _plan(),
        STANDARD_H264_SDR_V1,
        H264_MF_SOFTWARE_CANDIDATE_V1,
    )
    assert spec.provider_id == ProviderId.H264_MF.value
    assert spec.video_encoder_name == "h264_mf"
    assert spec.encoder_input_pixel_format == "nv12"
    assert spec.hardware_encoding is False
    assert spec.quality_value == 70
    assert spec.h264_level_policy is H264LevelPolicy.DERIVE_AND_VALIDATE
    assert spec.h264_level is None
    assert spec.scene_cut_policy is SceneCutPolicy.DERIVE_AND_VALIDATE


def test_source_color_requires_complete_declared_bt709_limited() -> None:
    spec = resolve_encoding_spec(
        _plan(),
        STANDARD_H264_SDR_V1,
        LIBX264_REFERENCE_V1,
    )
    validate_source_color(_bt709_observation(), spec)

    with pytest.raises(ExportBackendError) as missing:
        validate_source_color(
            replace(_bt709_observation(), primaries=None),
            spec,
        )
    with pytest.raises(ExportBackendError) as full_range:
        validate_source_color(
            replace(_bt709_observation(), range=None),
            spec,
        )

    assert missing.value.code is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED
    assert full_range.value.code is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED


def test_canonical_frame_and_audio_descriptors_reject_timestamp_gaps() -> None:
    assert VideoFrameDescriptor(0, 0, 1).pts == 0
    with pytest.raises(ValueError):
        VideoFrameDescriptor(1, 0, 1)

    blocks = (
        AudioBlockDescriptor(0, 4_800),
        AudioBlockDescriptor(4_800, 2_400),
    )
    validate_audio_block_partition(blocks, expected_sample_count=7_200)
    with pytest.raises(ExportBackendError) as gap:
        validate_audio_block_partition(
            (AudioBlockDescriptor(0, 4_800), AudioBlockDescriptor(4_801, 1)),
            expected_sample_count=4_802,
        )
    assert gap.value.code is ExportBackendErrorCode.TIMESTAMP_VIOLATION
