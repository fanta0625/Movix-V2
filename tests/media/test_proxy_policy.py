"""Import-time proxy trigger policy: explainable, resolution-independent.

These cases pin the *prediction* rules: spatial load, temporal load and decode
complexity/capability decide together, a real 3840x2088 recording is covered
without a special case, a small hard-to-decode source is covered, and an unknown
fact is never reported as "certainly lightweight". Thresholds and versions are
owned by the policy; no test here duplicates a magic number.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.media import (
    DEFAULT_PROXY_TRIGGER_POLICY,
    PROXY_TRIGGER_POLICY_VERSION,
    ProxyMode,
    ProxySourceFacts,
    ProxyTriggerPolicy,
    ProxyTriggerReason,
    evaluate_proxy_trigger,
)


def _facts(
    width: int,
    height: int,
    *,
    fps: Fraction | None = Fraction(30),
    proven: bool = True,
    codec: str | None = "h264",
    bit_depth: int | None = 8,
    chroma: str | None = "4:2:0",
    color_transfer: str | None = None,
    hardware_available: bool | None = None,
    hardware_speedup: Fraction | None = None,
) -> ProxySourceFacts:
    return ProxySourceFacts(
        coded_width=width,
        coded_height=height,
        declared_frame_rate=fps,
        frame_rate_proven=proven,
        codec=codec,
        bit_depth=bit_depth,
        chroma_subsampling=chroma,
        color_transfer=color_transfer,
        hardware_decode_available=hardware_available,
        measured_hardware_speedup=hardware_speedup,
    )


def _reasons(decision) -> set[ProxyTriggerReason]:
    return set(decision.reasons)


def test_the_non_standard_uhd_recording_is_covered_without_a_special_case() -> None:
    """A real 3840x2088 screen recording is not standard UHD and must still count.

    The old rule compared against exactly 3840x2160 and silently skipped this
    file; the policy compares a *ratio* of the UHD reference raster.
    """

    decision = evaluate_proxy_trigger(
        _facts(3840, 2088, codec="h264", bit_depth=8, chroma="4:2:0")
    )
    assert decision.generate is True
    assert ProxyTriggerReason.SPATIAL_LOAD in _reasons(decision)
    assert decision.pixels == 3840 * 2088
    assert decision.spatial_load is not None
    assert Fraction(9, 10) <= decision.spatial_load < 1
    assert decision.policy_version == PROXY_TRIGGER_POLICY_VERSION
    assert decision.spatial_load is not None


@pytest.mark.parametrize(
    ("name", "facts", "expected"),
    (
        (
            "standard UHD",
            _facts(3840, 2160),
            ProxyTriggerReason.SPATIAL_LOAD,
        ),
        (
            "portrait high resolution (2160x3840)",
            _facts(2160, 3840),
            ProxyTriggerReason.SPATIAL_LOAD,
        ),
        (
            "ultra-wide 5120x1440 at 30 fps",
            _facts(5120, 1440),
            ProxyTriggerReason.PIXEL_THROUGHPUT,
        ),
        (
            "1440p at 60 fps",
            _facts(2560, 1440, fps=Fraction(60)),
            ProxyTriggerReason.PIXEL_THROUGHPUT,
        ),
        (
            "1080p at 120 fps",
            _facts(1920, 1080, fps=Fraction(120)),
            ProxyTriggerReason.PIXEL_THROUGHPUT,
        ),
        (
            "small 10-bit HEVC",
            _facts(1280, 720, codec="hevc", bit_depth=10),
            ProxyTriggerReason.DECODE_FORMAT_RISK,
        ),
        (
            "small AV1",
            _facts(1280, 720, codec="av1"),
            ProxyTriggerReason.DECODE_FORMAT_RISK,
        ),
        (
            "4:2:2 chroma",
            _facts(1280, 720, chroma="4:2:2"),
            ProxyTriggerReason.DECODE_FORMAT_RISK,
        ),
        (
            "HDR transfer",
            _facts(1280, 720, color_transfer="smpte2084"),
            ProxyTriggerReason.DECODE_FORMAT_RISK,
        ),
    ),
)
def test_prediction_covers_every_shape_and_decode_risk(
    name: str,
    facts: ProxySourceFacts,
    expected: ProxyTriggerReason,
) -> None:
    decision = evaluate_proxy_trigger(facts)
    assert decision.generate is True, name
    assert expected in _reasons(decision), name


def test_a_lightweight_source_is_not_proxied() -> None:
    decision = evaluate_proxy_trigger(
        _facts(1920, 1080, fps=Fraction(30))
    )
    assert decision.generate is False
    assert decision.reasons == (ProxyTriggerReason.LIGHTWEIGHT_SOURCE,)
    assert decision.unknowns == ("decode_capability",)


def test_1080p_at_60_fps_is_not_forced_but_is_not_called_slow_either() -> None:
    decision = evaluate_proxy_trigger(
        _facts(1920, 1080, fps=Fraction(60))
    )
    # Moderate temporal load on a small raster is not a proxy reason by itself.
    assert decision.generate is False


def test_unknown_facts_are_never_reported_as_certainly_lightweight() -> None:
    unknown_codec = evaluate_proxy_trigger(
        _facts(1920, 1080, codec=None, bit_depth=None, chroma=None)
    )
    assert unknown_codec.generate is False
    assert ProxyTriggerReason.LIGHTWEIGHT_SOURCE not in _reasons(unknown_codec)
    assert ProxyTriggerReason.UNKNOWN_DECODE_FACTS in _reasons(unknown_codec)
    assert {"codec", "bit_depth", "chroma_subsampling"} <= set(
        unknown_codec.unknowns
    )

    unknown_rate = evaluate_proxy_trigger(_facts(1920, 1080, fps=None))
    assert unknown_rate.generate is False
    assert ProxyTriggerReason.LIGHTWEIGHT_SOURCE not in _reasons(unknown_rate)
    assert ProxyTriggerReason.UNKNOWN_FRAME_RATE in _reasons(unknown_rate)


def test_unknown_frame_rate_at_1440p_is_a_risk_not_a_lightweight_verdict() -> None:
    decision = evaluate_proxy_trigger(
        _facts(2560, 1440, fps=None, codec="h264")
    )
    assert decision.generate is True
    assert ProxyTriggerReason.UNKNOWN_FRAME_RATE in _reasons(decision)


def test_unknown_codec_at_a_medium_raster_is_a_risk() -> None:
    decision = evaluate_proxy_trigger(
        _facts(2560, 1440, codec=None, bit_depth=None, chroma=None)
    )
    assert decision.generate is True
    assert ProxyTriggerReason.UNKNOWN_DECODE_FACTS in _reasons(decision)


def test_declared_frame_rate_is_a_hint_and_marks_unproven_cadence() -> None:
    proven = evaluate_proxy_trigger(_facts(1280, 720, fps=Fraction(30)))
    unproven = evaluate_proxy_trigger(
        _facts(1280, 720, fps=Fraction(30), proven=False)
    )
    assert proven.unknowns == ("decode_capability",)
    assert "frame_rate_cadence" in unproven.unknowns
    # The hint still feeds the throughput estimate; it is not discarded.
    assert unproven.pixels_per_second == proven.pixels_per_second


def test_measured_hardware_benefit_is_the_only_capability_that_lowers_risk() -> None:
    plain_hevc = _facts(1280, 720, codec="hevc", bit_depth=10)
    available_only = ProxySourceFacts(
        coded_width=plain_hevc.coded_width,
        coded_height=plain_hevc.coded_height,
        declared_frame_rate=plain_hevc.declared_frame_rate,
        frame_rate_proven=True,
        codec=plain_hevc.codec,
        bit_depth=plain_hevc.bit_depth,
        chroma_subsampling=plain_hevc.chroma_subsampling,
        hardware_decode_available=True,
    )
    measured = ProxySourceFacts(
        coded_width=plain_hevc.coded_width,
        coded_height=plain_hevc.coded_height,
        declared_frame_rate=plain_hevc.declared_frame_rate,
        frame_rate_proven=True,
        codec=plain_hevc.codec,
        bit_depth=plain_hevc.bit_depth,
        chroma_subsampling=plain_hevc.chroma_subsampling,
        hardware_decode_available=True,
        measured_hardware_speedup=Fraction(3, 2),
    )
    assert evaluate_proxy_trigger(plain_hevc).generate is True
    # A platform claim without a measurement is still a risk.
    assert evaluate_proxy_trigger(available_only).generate is True
    assert "decode_capability_benefit" in evaluate_proxy_trigger(
        available_only
    ).unknowns
    benefited = evaluate_proxy_trigger(measured)
    assert benefited.generate is False
    assert ProxyTriggerReason.HARDWARE_DECODE_MEASURED_BENEFIT in _reasons(
        benefited
    )


def test_force_overrides_the_prediction_and_off_forbids_it() -> None:
    light = _facts(640, 480)
    forced = evaluate_proxy_trigger(light, mode=ProxyMode.FORCE)
    assert forced.generate is True
    assert forced.reasons[0] is ProxyTriggerReason.USER_FORCE
    off = evaluate_proxy_trigger(_facts(3840, 2160), mode=ProxyMode.OFF)
    assert off.generate is False
    assert off.reasons == (ProxyTriggerReason.USER_OFF,)


def test_a_policy_with_inconsistent_bounds_is_rejected() -> None:
    with pytest.raises(ValueError):
        ProxyTriggerPolicy(
            high_spatial_load=Fraction(1, 4),
            medium_spatial_load=Fraction(1, 2),
        )
    with pytest.raises(ValueError):
        ProxyTriggerPolicy(
            high_throughput_load=Fraction(1, 4),
            moderate_throughput_load=Fraction(1, 2),
        )
    assert DEFAULT_PROXY_TRIGGER_POLICY.version == PROXY_TRIGGER_POLICY_VERSION
