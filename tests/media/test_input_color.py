"""Input color facts, readiness policy and the shared grading kernel."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import (
    ClipColorAdjustments,
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorRange,
    VideoColorInterpretation,
)
from movix.media import (
    AssetObservedMedia,
    ColorFieldState,
    ColorReadinessState,
    MediaLocationObservation,
    MediaUriKind,
    VideoColorFacts,
    VideoColorState,
    derive_color_interpretation,
    observe_media_target,
    observe_video_color,
    resolve_color_readiness,
)
from tests.core.support import local_media_target
from movix.media.color import color_grade_kernel, white_balance_gains
from tests.media.support import color_facts
FIXTURE_DIRECTORY = Path(__file__).resolve().parents[1] / "fixtures" / "media"


def _facts(**values) -> VideoColorFacts:
    base = dict(
        primaries=None,
        transfer=None,
        matrix=None,
        range=None,
        primaries_state=ColorFieldState.UNSPECIFIED,
        transfer_state=ColorFieldState.UNSPECIFIED,
        matrix_state=ColorFieldState.UNSPECIFIED,
        range_state=ColorFieldState.UNSPECIFIED,
        bit_depth=8,
        media_size_bytes=10,
        media_modified_time_ns=20,
    )
    base.update(values)
    return VideoColorFacts(**base)


def test_declared_full_range_is_ready() -> None:
    facts = _facts(
        range=ColorRange.FULL,
        range_state=ColorFieldState.TARGET,
        raw_range=2,
        primaries="bt709",
        transfer="bt709",
        matrix="bt709",
        primaries_state=ColorFieldState.TARGET,
        transfer_state=ColorFieldState.TARGET,
        matrix_state=ColorFieldState.TARGET,
    )
    assert facts.state is VideoColorState.COMPLETE_SUPPORTED
    readiness = resolve_color_readiness(facts, None)
    assert readiness.state is ColorReadinessState.READY
    assert readiness.range is ColorRange.FULL


def test_untagged_fixture_is_missing_and_tagged_fixture_is_complete() -> None:
    missing = observe_video_color(
        FIXTURE_DIRECTORY / "preview_25fps.mp4", 0
    )
    assert missing.state is VideoColorState.MISSING
    assert missing.primaries is None
    assert set(missing.missing_fields) == {
        ColorMetadataField.PRIMARIES,
        ColorMetadataField.TRANSFER,
        ColorMetadataField.MATRIX,
        ColorMetadataField.RANGE,
    }

    complete = observe_video_color(
        FIXTURE_DIRECTORY / "export_bt709_vfr.mp4", 0
    )
    assert complete.state is VideoColorState.COMPLETE_SUPPORTED
    assert complete.primaries == "bt709"
    assert complete.matrix == "bt709"
    assert complete.range is ColorRange.LIMITED
    assert complete.bit_depth == 8


def _observe_asset(name: str):
    path = FIXTURE_DIRECTORY / name
    target = local_media_target(str(path))
    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    return observe_media_target("asset-color", target, location=location)


def test_media_observation_owner_carries_fresh_color_facts() -> None:
    missing = _observe_asset("preview_25fps.mp4")
    assert isinstance(missing, AssetObservedMedia)
    assert len(missing.video_color) == 1
    assert missing.video_color[0].facts.state is VideoColorState.MISSING
    assert (
        missing.video_color[0].facts.media_size_bytes,
        missing.video_color[0].facts.media_modified_time_ns,
    ) == (
        missing.revision_signature.size_bytes,
        missing.revision_signature.modified_time_ns,
    )

    complete = _observe_asset("export_bt709_vfr.mp4")
    assert isinstance(complete, AssetObservedMedia)
    assert (
        complete.video_color[0].facts.state
        is VideoColorState.COMPLETE_SUPPORTED
    )


def test_observation_reports_a_media_revision_and_rejects_wrong_stream() -> None:
    facts = observe_video_color(FIXTURE_DIRECTORY / "video_only.mp4", 0)
    assert facts.media_size_bytes > 0
    assert facts.media_modified_time_ns > 0
    with pytest.raises(Exception):
        observe_video_color(FIXTURE_DIRECTORY / "av_sync_preview.mp4", 1)


def test_conflicting_and_unsupported_signals_never_resolve_ready() -> None:
    conflicting = _facts(
        primaries_state=ColorFieldState.CONFLICTING,
        transfer="bt709",
        transfer_state=ColorFieldState.TARGET,
        matrix="bt709",
        matrix_state=ColorFieldState.TARGET,
        range=ColorRange.LIMITED,
        range_state=ColorFieldState.TARGET,
        primaries="bt709",
    )
    assert conflicting.state is VideoColorState.CONFLICTING
    assert (
        resolve_color_readiness(conflicting, None).state
        is ColorReadinessState.CONFLICT_BLOCKED
    )

    unsupported = _facts(
        primaries="bt2020",
        primaries_state=ColorFieldState.TARGET,
        transfer="smpte2084",
        transfer_state=ColorFieldState.TARGET,
        matrix="bt2020_ncl",
        matrix_state=ColorFieldState.TARGET,
        range=ColorRange.LIMITED,
        range_state=ColorFieldState.TARGET,
        bit_depth=10,
    )
    assert unsupported.state is VideoColorState.UNSUPPORTED
    assert (
        resolve_color_readiness(unsupported, None).state
        is ColorReadinessState.UNSUPPORTED_BLOCKED
    )


def test_missing_without_a_proven_hd_raster_requires_confirmation() -> None:
    facts = _facts()
    blocked = resolve_color_readiness(facts, None)
    assert blocked.state is ColorReadinessState.CONFIRMATION_REQUIRED
    assert blocked.blocking_reason == "confirmation_required"
    assert blocked.assumed_fields == ()


def test_missing_hd_sdr_metadata_uses_the_documented_default() -> None:
    facts = _facts(coded_width_pixels=3_840, coded_height_pixels=2_088)
    readiness = resolve_color_readiness(facts, None)
    assert readiness.state is ColorReadinessState.READY
    assert readiness.uses_default_assumption
    assert readiness.assumed_fields == (
        ColorMetadataField.PRIMARIES,
        ColorMetadataField.TRANSFER,
        ColorMetadataField.MATRIX,
        ColorMetadataField.RANGE,
    )
    assert readiness.matrix is ColorMatrix.BT709
    assert readiness.range is ColorRange.LIMITED
    # The observation itself stays honest: the file reported nothing.
    assert facts.state is VideoColorState.MISSING
    assert readiness.interpretation is None


@pytest.mark.parametrize(
    ("width", "height"),
    ((1_280, 720), (720, 1_280), (1_920, 1_080), (3_840, 2_088)),
)
def test_default_interpretation_applies_to_supported_sdr_hd(
    width: int, height: int,
) -> None:
    readiness = resolve_color_readiness(
        _facts(coded_width_pixels=width, coded_height_pixels=height), None
    )
    assert readiness.state is ColorReadinessState.READY
    assert readiness.uses_default_assumption


@pytest.mark.parametrize(
    ("width", "height"), ((640, 360), (1_024, 576), (720, 480))
)
def test_default_interpretation_stays_off_below_hd(
    width: int, height: int,
) -> None:
    blocked = resolve_color_readiness(
        _facts(coded_width_pixels=width, coded_height_pixels=height), None
    )
    assert blocked.state is ColorReadinessState.CONFIRMATION_REQUIRED
    assert blocked.assumed_fields == ()


def test_default_interpretation_stays_off_for_deep_or_wide_gamut() -> None:
    deep = _facts(
        coded_width_pixels=1_920,
        coded_height_pixels=1_080,
        bit_depth=10,
    )
    assert (
        resolve_color_readiness(deep, None).state
        is ColorReadinessState.UNSUPPORTED_BLOCKED
    )


def test_default_interpretation_never_overrides_conflict_or_hdr() -> None:
    conflicting = _facts(
        coded_width_pixels=1_920,
        coded_height_pixels=1_080,
        primaries_state=ColorFieldState.CONFLICTING,
    )
    assert (
        resolve_color_readiness(conflicting, None).state
        is ColorReadinessState.CONFLICT_BLOCKED
    )
    hdr = _facts(
        coded_width_pixels=3_840,
        coded_height_pixels=2_160,
        primaries="bt2020",
        primaries_state=ColorFieldState.TARGET,
        raw_primaries=9,
    )
    readiness = resolve_color_readiness(hdr, None)
    assert readiness.state is ColorReadinessState.UNSUPPORTED_BLOCKED
    assert not readiness.uses_default_assumption


def test_partial_confirmation_assumes_only_the_remaining_fields() -> None:
    facts = _facts(coded_width_pixels=1_920, coded_height_pixels=1_080)
    partial = VideoColorInterpretation(
        "asset",
        "stream",
        origin=ColorInterpretationOrigin.CONFIRMED,
        confirmed_fields=(ColorMetadataField.MATRIX, ColorMetadataField.RANGE),
        source_size_bytes=facts.media_size_bytes,
        source_modified_time_ns=facts.media_modified_time_ns,
    )
    readiness = resolve_color_readiness(facts, partial)
    assert readiness.state is ColorReadinessState.READY
    assert readiness.interpretation is partial
    assert readiness.assumed_fields == (
        ColorMetadataField.PRIMARIES,
        ColorMetadataField.TRANSFER,
    )


def test_derived_interpretation_cannot_authorize_missing_fields() -> None:
    facts = _facts()
    derived = VideoColorInterpretation(
        "asset",
        "stream",
        origin=ColorInterpretationOrigin.DERIVED,
        source_size_bytes=facts.media_size_bytes,
        source_modified_time_ns=facts.media_modified_time_ns,
    )
    readiness = resolve_color_readiness(facts, derived)
    assert readiness.state is ColorReadinessState.CONFIRMATION_REQUIRED
    assert readiness.interpretation is derived


def test_partial_confirmation_cannot_authorize_remaining_missing_fields() -> None:
    facts = _facts()
    partial = VideoColorInterpretation(
        "asset",
        "stream",
        origin=ColorInterpretationOrigin.CONFIRMED,
        confirmed_fields=(ColorMetadataField.PRIMARIES,),
        source_size_bytes=facts.media_size_bytes,
        source_modified_time_ns=facts.media_modified_time_ns,
    )
    assert (
        resolve_color_readiness(facts, partial).state
        is ColorReadinessState.CONFIRMATION_REQUIRED
    )

    complete = VideoColorInterpretation(
        "asset",
        "stream",
        origin=ColorInterpretationOrigin.CONFIRMED,
        confirmed_fields=tuple(facts.missing_fields),
        source_size_bytes=facts.media_size_bytes,
        source_modified_time_ns=facts.media_modified_time_ns,
    )
    assert (
        resolve_color_readiness(facts, complete).state
        is ColorReadinessState.READY
    )


def test_complete_metadata_is_ready_without_confirmation() -> None:
    facts = color_facts()
    readiness = resolve_color_readiness(facts, None)
    assert readiness.state is ColorReadinessState.READY


def test_confirmed_interpretation_is_bound_to_the_media_revision() -> None:
    facts = _facts()
    confirmed = VideoColorInterpretation(
        "asset",
        "stream",
        origin=ColorInterpretationOrigin.CONFIRMED,
        confirmed_fields=tuple(facts.missing_fields),
        source_size_bytes=facts.media_size_bytes,
        source_modified_time_ns=facts.media_modified_time_ns,
    )
    ready = resolve_color_readiness(facts, confirmed)
    assert ready.state is ColorReadinessState.READY

    changed = _facts(media_size_bytes=11, media_modified_time_ns=20)
    stale = resolve_color_readiness(changed, confirmed)
    assert stale.state is ColorReadinessState.STALE


def test_complete_observation_derives_a_revision_bound_interpretation() -> None:
    facts = _facts(
        primaries="bt709",
        primaries_state=ColorFieldState.TARGET,
        transfer="bt709",
        transfer_state=ColorFieldState.TARGET,
        matrix="bt709",
        matrix_state=ColorFieldState.TARGET,
        range=ColorRange.LIMITED,
        range_state=ColorFieldState.TARGET,
    )
    interpretation = derive_color_interpretation("asset", "stream", facts)
    assert interpretation is not None
    assert interpretation.primaries.value == "bt709"
    assert interpretation.source_size_bytes == facts.media_size_bytes
    assert (
        resolve_color_readiness(facts, interpretation).state
        is ColorReadinessState.READY
    )


def test_white_balance_is_exactly_neutral_and_directional() -> None:
    assert white_balance_gains(6500.0, 0.0) == (1.0, 1.0, 1.0)

    cool_red, _cool_green, cool_blue = white_balance_gains(3200.0, 0.0)
    warm_red, _warm_green, warm_blue = white_balance_gains(9300.0, 0.0)
    assert cool_red < 1.0 < cool_blue
    assert warm_blue < 1.0 < warm_red

    _red, magenta_green, magenta_blue = white_balance_gains(6500.0, 50.0)
    _red2, green_green, green_blue = white_balance_gains(6500.0, -50.0)
    assert magenta_green < 1.0 < magenta_blue
    assert green_blue < 1.0 < green_green


def test_grade_kernel_resolves_units_once() -> None:
    neutral = color_grade_kernel(ClipColorAdjustments())
    assert neutral.exposure_gain == 1.0
    assert neutral.contrast == 1.0
    assert neutral.saturation == 1.0
    assert neutral.red_gain == neutral.green_gain == neutral.blue_gain == 1.0

    kernel = color_grade_kernel(
        ClipColorAdjustments(
            exposure_stops=Fraction(1),
            contrast=Fraction(3, 2),
            saturation=Fraction(1, 2),
        )
    )
    assert kernel.exposure_gain == 2.0
    assert kernel.contrast == 1.5
    assert kernel.saturation == 0.5
