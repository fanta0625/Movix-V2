"""Preview decode backend selection: software by default, hardware only if faster.

There is one Preview decoder owner; this module owns the *choice* of its decode
ability. Hardware is only selected when it is available **and** measured faster
on the same source, because Preview reads every frame back to CPU memory. The
decision must be diagnosable and must never create a second decode route.
"""

from __future__ import annotations

import pytest

from movix.media import (
    PreviewDecodeBackend,
    PreviewDecodeMeasurement,
    PreviewHardwareSupport,
    PreviewSourceDecodeFacts,
    available_hardware_decode_devices,
    preview_decode_diagnostics,
    probe_preview_decode_capability,
    select_preview_decode_backend,
)


def _facts(
    *,
    codec: str = "h264",
    width: int = 3840,
    height: int = 2160,
    bit_depth: int = 8,
    hdr: bool = False,
    platform: str = "win32",
) -> PreviewSourceDecodeFacts:
    return PreviewSourceDecodeFacts(
        codec,
        width,
        height,
        bit_depth,
        hdr,
        platform,
    )


def _measurement(
    *,
    software: float = 24.0,
    hardware: float = 41.0,
    backend: str = "d3d11va",
) -> PreviewDecodeMeasurement:
    return PreviewDecodeMeasurement(
        hardware_backend=backend,
        software_frame_ms=software,
        hardware_frame_ms=hardware,
        sample="4k_h264_long_gop",
    )


def test_unmeasured_hardware_never_becomes_the_preview_backend() -> None:
    capability = select_preview_decode_backend(
        _facts(),
        hardware_available=True,
    )
    assert capability.backend is PreviewDecodeBackend.SOFTWARE
    assert capability.hardware_support is PreviewHardwareSupport.UNMEASURED
    assert capability.reason == "hardware_decode_unmeasured"


def test_hardware_that_is_slower_than_software_is_rejected_with_evidence() -> None:
    measurement = _measurement(software=24.0, hardware=41.0)
    capability = select_preview_decode_backend(
        _facts(),
        hardware_available=True,
        measurement=measurement,
    )
    assert capability.backend is PreviewDecodeBackend.SOFTWARE
    assert (
        capability.hardware_support
        is PreviewHardwareSupport.SLOWER_THAN_SOFTWARE
    )
    assert capability.reason.startswith("hardware_readback_not_faster")
    diagnostics = preview_decode_diagnostics(capability)
    assert diagnostics["backend"] == "software"
    assert diagnostics["hardware_frame_ms"] == 41.0
    assert diagnostics["software_frame_ms"] == 24.0
    assert diagnostics["hardware_speedup"] == pytest.approx(24.0 / 41.0)


def test_measured_faster_hardware_is_selected() -> None:
    capability = select_preview_decode_backend(
        _facts(codec="hevc", bit_depth=8),
        hardware_available=True,
        measurement=_measurement(software=60.0, hardware=18.0, backend="d3d11va"),
    )
    assert capability.backend is PreviewDecodeBackend.HARDWARE
    assert capability.uses_hardware is True
    assert capability.hardware_support is PreviewHardwareSupport.AVAILABLE
    assert capability.reason.startswith("hardware_measured_faster")


def test_unavailable_hardware_and_disabled_flag_stay_on_software() -> None:
    unavailable = select_preview_decode_backend(
        _facts(),
        hardware_available=False,
        measurement=_measurement(software=60.0, hardware=10.0),
    )
    assert unavailable.backend is PreviewDecodeBackend.SOFTWARE
    assert (
        unavailable.hardware_support is PreviewHardwareSupport.UNSUPPORTED
    )
    assert unavailable.reason == "no_hardware_decoder"

    disabled = select_preview_decode_backend(
        _facts(),
        hardware_available=True,
        measurement=_measurement(software=60.0, hardware=10.0),
        hardware_enabled=False,
    )
    assert disabled.backend is PreviewDecodeBackend.SOFTWARE
    assert disabled.hardware_support is PreviewHardwareSupport.DISABLED
    assert disabled.reason == "hardware_decode_disabled"


def test_unmeasured_platforms_high_bit_depth_and_hdr_stay_on_software() -> None:
    for facts, reason in (
        (_facts(platform="linux"), "platform_unmeasured"),
        (_facts(bit_depth=10), "high_bit_depth_or_hdr_unverified"),
        (_facts(hdr=True), "high_bit_depth_or_hdr_unverified"),
        (_facts(codec="prores"), "codec_not_accelerated"),
    ):
        capability = select_preview_decode_backend(
            facts,
            hardware_available=True,
            measurement=_measurement(software=60.0, hardware=10.0),
        )
        assert capability.backend is PreviewDecodeBackend.SOFTWARE
        assert capability.reason.startswith(reason), capability.reason


def test_measurement_must_be_a_real_number_pair() -> None:
    with pytest.raises(ValueError):
        PreviewDecodeMeasurement("", 1.0, 1.0)
    with pytest.raises(ValueError):
        PreviewDecodeMeasurement("d3d11va", -1.0, 1.0)
    with pytest.raises(ValueError):
        PreviewSourceDecodeFacts("", 3840, 2160)
    with pytest.raises(ValueError):
        PreviewSourceDecodeFacts("h264", 0, 2160)


def test_probe_is_diagnostic_and_never_opens_a_decoder() -> None:
    capability = probe_preview_decode_capability(_facts())
    diagnostics = preview_decode_diagnostics(capability)
    assert diagnostics["backend"] in ("software", "hardware")
    assert diagnostics["codec"] == "h264"
    assert diagnostics["width"] == 3840
    assert isinstance(diagnostics["hardware_devices"], list)
    # The probe reports the device enumeration of this host verbatim.
    assert capacity_matches_devices(diagnostics)
    assert isinstance(available_hardware_decode_devices(), tuple)


def capacity_matches_devices(diagnostics: dict) -> bool:
    return diagnostics["hardware_devices"] == list(
        available_hardware_decode_devices()
    )
