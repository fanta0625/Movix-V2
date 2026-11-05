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
    ExportChromaSubsampling,
    ExportPresetId,
    H264_MF_SOFTWARE_CANDIDATE_V1,
    LIBX264_REFERENCE_V1,
    ProviderId,
    RateControlMode,
    STANDARD_H264_SDR_V1,
    STANDARD_H264_SDR_V2,
    SceneCutPolicy,
    H264LevelPolicy,
    SourceColorObservation,
    SourceColorFieldState,
    SourceColorPolicy,
    VideoFrameDescriptor,
    resolve_encoding_spec,
    validate_audio_block_partition,
    validate_source_color,
)

from .support import build_test_export_plan, make_export_scenario


def _plan() -> object:
    rate = FrameRate(30_000, 1_001)
    scenario = make_export_scenario(
        edit_rate=rate,
        duration=Time.frames(60, rate),
    )
    return build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.PORTRAIT_1080P_V0_1,
    )


def _bt709_observation() -> SourceColorObservation:
    return SourceColorObservation(
        dynamic_range=SourceColorFieldState.TARGET,
        primaries=SourceColorFieldState.TARGET,
        transfer=SourceColorFieldState.TARGET,
        matrix=SourceColorFieldState.TARGET,
        range=SourceColorFieldState.TARGET,
        sample_aspect_ratio_numerator=1,
        sample_aspect_ratio_denominator=1,
        width=1_920,
        height=1_080,
        bit_depth=8,
        chroma_subsampling=ExportChromaSubsampling.YUV420,
        pixel_format="yuv420p",
        raw_primaries=1,
        raw_transfer=1,
        raw_matrix=1,
        raw_range=1,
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


@pytest.mark.parametrize(
    "provider",
    (LIBX264_REFERENCE_V1, H264_MF_SOFTWARE_CANDIDATE_V1),
)
def test_profile_v2_changes_only_source_color_policy_not_provider_mapping(
    provider,
) -> None:
    plan = _plan()
    v1 = resolve_encoding_spec(plan, STANDARD_H264_SDR_V1, provider)
    v2 = resolve_encoding_spec(plan, STANDARD_H264_SDR_V2, provider)

    assert v2.provider_revision == v1.provider_revision == 1
    assert replace(
        v2,
        profile_revision=v1.profile_revision,
        source_color_policy=v1.source_color_policy,
    ) == v1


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
    decision = validate_source_color(_bt709_observation(), spec)
    assert not decision.assumed_bt709_limited

    with pytest.raises(ExportBackendError) as missing:
        validate_source_color(
            replace(
                _bt709_observation(),
                primaries=SourceColorFieldState.UNSPECIFIED,
                raw_primaries=2,
            ),
            spec,
        )
    with pytest.raises(ExportBackendError) as full_range:
        validate_source_color(
            replace(
                _bt709_observation(),
                range=SourceColorFieldState.CONFLICTING,
                raw_range=2,
            ),
            spec,
        )

    assert missing.value.code is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED
    assert full_range.value.code is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED


@pytest.mark.parametrize(
    "missing_fields",
    (
        ("primaries", "transfer", "matrix", "range"),
        ("primaries",),
        ("transfer", "range"),
        ("matrix",),
    ),
)
def test_v2_missing_hd_fields_become_the_documented_default_assumption(
    missing_fields: tuple[str, ...],
) -> None:
    """V2 implements the documented SDR default, V1 keeps requiring consent."""

    spec = resolve_encoding_spec(
        _plan(),
        STANDARD_H264_SDR_V2,
        LIBX264_REFERENCE_V1,
    )
    strict = resolve_encoding_spec(
        _plan(),
        STANDARD_H264_SDR_V1,
        LIBX264_REFERENCE_V1,
    )
    changes = {
        field: SourceColorFieldState.UNSPECIFIED for field in missing_fields
    }
    changes.update(
        {f"raw_{field}": 0 if field == "range" else 2 for field in missing_fields}
    )
    if "transfer" in missing_fields:
        changes["dynamic_range"] = SourceColorFieldState.UNSPECIFIED
    observation = replace(_bt709_observation(), **changes)

    # V1 is unchanged: an unconfirmed missing field is never authorized.
    with pytest.raises(ExportBackendError):
        validate_source_color(observation, strict)

    decision = validate_source_color(observation, spec)
    assert decision.assumed_bt709_limited
    assert decision.assumed_fields == tuple(sorted(missing_fields))
    assert decision.confirmed_fields == ()

    # An explicit confirmation still wins and is not reported as assumed.
    confirmed = validate_source_color(
        observation,
        spec,
        confirmed_missing_fields=missing_fields,
    )
    assert not confirmed.assumed_bt709_limited
    assert confirmed.assumed_fields == ()
    assert confirmed.confirmed_fields == tuple(sorted(missing_fields))
    assert spec.profile_revision == 2
    assert spec.source_color_policy is (
        SourceColorPolicy.ASSUME_UNSPECIFIED_HD_BT709_LIMITED
    )


@pytest.mark.parametrize(
    ("changes", "reason"),
    (
        ({"range": SourceColorFieldState.CONFLICTING, "raw_range": 2}, "full"),
        (
            {"primaries": SourceColorFieldState.CONFLICTING, "raw_primaries": 9},
            "bt2020",
        ),
        (
            {
                "transfer": SourceColorFieldState.CONFLICTING,
                "dynamic_range": SourceColorFieldState.CONFLICTING,
                "raw_transfer": 16,
            },
            "pq",
        ),
        ({"bit_depth": 10, "pixel_format": "yuv420p10le"}, "10-bit"),
        ({"chroma_subsampling": None, "pixel_format": "yuv422p"}, "4:2:2"),
        ({"chroma_subsampling": None, "pixel_format": "rgb24"}, "rgb"),
        ({"sample_aspect_ratio_numerator": 17}, "anamorphic-out-of-range"),
        (
            {
                "width": 640,
                "height": 480,
                "primaries": SourceColorFieldState.UNSPECIFIED,
                "raw_primaries": 2,
            },
            "unspecified-sd",
        ),
    ),
)
def test_v2_rejects_conflicts_and_sources_outside_assumption_envelope(
    changes: dict[str, object],
    reason: str,
) -> None:
    del reason
    spec = resolve_encoding_spec(
        _plan(),
        STANDARD_H264_SDR_V2,
        LIBX264_REFERENCE_V1,
    )
    with pytest.raises(ExportBackendError) as captured:
        validate_source_color(replace(_bt709_observation(), **changes), spec)

    assert captured.value.code is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED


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


def test_source_pixel_aspect_accepts_bounded_anamorphic_and_normalizes_output() -> None:
    spec = resolve_encoding_spec(
        _plan(),
        STANDARD_H264_SDR_V1,
        LIBX264_REFERENCE_V1,
    )
    decision = validate_source_color(
        replace(
            _bt709_observation(),
            sample_aspect_ratio_numerator=2,
            sample_aspect_ratio_denominator=1,
        ),
        spec,
    )
    assert not decision.assumed_bt709_limited

    # A missing source pixel aspect is the explicit square-pixel normalization.
    decision = validate_source_color(
        replace(
            _bt709_observation(),
            sample_aspect_ratio_numerator=None,
            sample_aspect_ratio_denominator=None,
        ),
        spec,
    )
    assert not decision.assumed_bt709_limited


def test_source_pixel_aspect_rejects_out_of_range_anamorphic() -> None:
    spec = resolve_encoding_spec(
        _plan(),
        STANDARD_H264_SDR_V1,
        LIBX264_REFERENCE_V1,
    )
    for numerator, denominator in ((17, 1), (1, 17)):
        with pytest.raises(ExportBackendError) as exc_info:
            validate_source_color(
                replace(
                    _bt709_observation(),
                    sample_aspect_ratio_numerator=numerator,
                    sample_aspect_ratio_denominator=denominator,
                ),
                spec,
            )
        assert exc_info.value.code is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED
