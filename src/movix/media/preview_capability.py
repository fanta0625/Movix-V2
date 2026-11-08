"""Preview decode backend capability and the software/hardware decision.

There is exactly **one** Preview decoder owner. This module does not open,
own or run a decoder: it records which capability that single owner should use
for one source, so the decision is diagnosable and testable instead of being
implied by whichever initialisation happened to succeed first.

Policy:

* Windows is the only platform where hardware decode was measured; other
  platforms stay on software until their own evidence exists;
* hardware is only chosen when it is both available and measurably **faster**
  than the software path for the same source, because the Program Preview
  pipeline reads every decoded frame back to CPU memory (YUV→RGB, compositor,
  Qt raster). GPU→CPU readback can make an "accelerated" decode slower, and a
  slower backend is not an improvement;
* a failed hardware initialisation never blocks Preview: the capability falls
  back to the same owner's software selection;
* both paths are the same owner's ability choice — never two decoders running
  at once, never a second Preview route;
* Export keeps its own full-quality path and never reads this decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import importlib.util
import sys

_ACCELERATED_CODECS = frozenset({"h264", "hevc", "av1"})
_MEASURED_PLATFORMS = frozenset({"windows", "win32"})

MIN_HARDWARE_SPEEDUP = 1.10
"""Smallest measured speedup that justifies switching decode backends.

Same-host measurements of a 4K H.264 synthetic clip reported 5.57 ms
(``d3d11va``) against 5.82 ms (software): a ~4% difference, well inside run-to-
run noise. Switching a shared decode path on noise would be a regression risk
for every source, so hardware must beat software by a real margin.
"""


class PreviewDecodeBackend(str, Enum):
    """Which decode ability the single Preview decoder owner is using."""

    SOFTWARE = "software"
    HARDWARE = "hardware"


class PreviewHardwareSupport(str, Enum):
    """Closed diagnostic state of the hardware decode candidate."""

    AVAILABLE = "available"
    UNSUPPORTED = "unsupported"
    DISABLED = "disabled"
    SLOWER_THAN_SOFTWARE = "slower_than_software"
    UNMEASURED = "unmeasured"


@dataclass(frozen=True, slots=True)
class PreviewSourceDecodeFacts:
    """Source facts the backend decision is bound to."""

    codec: str
    width_pixels: int
    height_pixels: int
    bit_depth: int = 8
    hdr: bool = False
    platform: str = sys.platform

    def __post_init__(self) -> None:
        if not isinstance(self.codec, str) or not self.codec:
            raise ValueError("codec must be a non-empty string")
        for name, value in (
            ("width_pixels", self.width_pixels),
            ("height_pixels", self.height_pixels),
            ("bit_depth", self.bit_depth),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value <= 0:
                raise ValueError(f"{name} must be positive")
        if not isinstance(self.hdr, bool):
            raise TypeError("hdr must be a bool")
        if not isinstance(self.platform, str) or not self.platform:
            raise ValueError("platform must be a non-empty string")

    @property
    def accelerated_codec(self) -> bool:
        return self.codec.lower() in _ACCELERATED_CODECS


@dataclass(frozen=True, slots=True)
class PreviewDecodeMeasurement:
    """Measured per-frame cost of both backends for one source."""

    hardware_backend: str
    software_frame_ms: float
    hardware_frame_ms: float
    sample: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.hardware_backend, str) or not self.hardware_backend:
            raise ValueError("hardware_backend must be a non-empty string")
        for name in ("software_frame_ms", "hardware_frame_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number")
            if value < 0:
                raise ValueError(f"{name} must be non-negative")
        if not isinstance(self.sample, str):
            raise TypeError("sample must be a string")

    @property
    def hardware_is_faster(self) -> bool:
        return self.hardware_frame_ms < self.software_frame_ms

    @property
    def speedup(self) -> float:
        """``software / hardware``; below 1.0 means hardware is slower."""

        if self.hardware_frame_ms <= 0:
            return 0.0
        return self.software_frame_ms / self.hardware_frame_ms


@dataclass(frozen=True, slots=True)
class PreviewDecodeCapability:
    """The single decode ability the Preview owner selected for one source."""

    backend: PreviewDecodeBackend
    hardware_support: PreviewHardwareSupport
    reason: str
    facts: PreviewSourceDecodeFacts
    measurement: PreviewDecodeMeasurement | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.backend, PreviewDecodeBackend):
            raise TypeError("backend must be a PreviewDecodeBackend")
        if not isinstance(self.hardware_support, PreviewHardwareSupport):
            raise TypeError(
                "hardware_support must be a PreviewHardwareSupport"
            )
        if not isinstance(self.reason, str) or not self.reason:
            raise ValueError("reason must be a non-empty string")
        if not isinstance(self.facts, PreviewSourceDecodeFacts):
            raise TypeError("facts must be PreviewSourceDecodeFacts")
        if self.measurement is not None and not isinstance(
            self.measurement, PreviewDecodeMeasurement
        ):
            raise TypeError(
                "measurement must be a PreviewDecodeMeasurement or None"
            )

    @property
    def uses_hardware(self) -> bool:
        return self.backend is PreviewDecodeBackend.HARDWARE


def select_preview_decode_backend(
    facts: PreviewSourceDecodeFacts,
    *,
    hardware_available: bool,
    measurement: PreviewDecodeMeasurement | None = None,
    hardware_enabled: bool = True,
) -> PreviewDecodeCapability:
    """The decode backend the one Preview owner must use for ``facts``.

    Pure decision: no decoder is opened and nothing is mutated. A measurement is
    required before hardware may be selected, so "accelerated" can never be an
    assumption.
    """

    if not isinstance(facts, PreviewSourceDecodeFacts):
        raise TypeError("facts must be PreviewSourceDecodeFacts")
    if not isinstance(hardware_available, bool):
        raise TypeError("hardware_available must be a bool")
    if not isinstance(hardware_enabled, bool):
        raise TypeError("hardware_enabled must be a bool")

    def software(
        support: PreviewHardwareSupport,
        reason: str,
    ) -> PreviewDecodeCapability:
        return PreviewDecodeCapability(
            PreviewDecodeBackend.SOFTWARE,
            support,
            reason,
            facts,
            measurement,
        )

    if not hardware_enabled:
        return software(PreviewHardwareSupport.DISABLED, "hardware_decode_disabled")
    if facts.platform not in _MEASURED_PLATFORMS:
        return software(
            PreviewHardwareSupport.UNSUPPORTED,
            f"platform_unmeasured:{facts.platform}",
        )
    if not facts.accelerated_codec:
        return software(
            PreviewHardwareSupport.UNSUPPORTED,
            f"codec_not_accelerated:{facts.codec}",
        )
    if not hardware_available:
        return software(
            PreviewHardwareSupport.UNSUPPORTED,
            "no_hardware_decoder",
        )
    if facts.hdr or facts.bit_depth > 8:
        # 10-bit/HDR hardware paths were never measured on the Preview
        # readback pipeline, so they stay on the proven software path.
        return software(
            PreviewHardwareSupport.UNSUPPORTED,
            "high_bit_depth_or_hdr_unverified",
        )
    if measurement is None:
        return software(
            PreviewHardwareSupport.UNMEASURED,
            "hardware_decode_unmeasured",
        )
    if measurement.speedup < MIN_HARDWARE_SPEEDUP:
        return software(
            PreviewHardwareSupport.SLOWER_THAN_SOFTWARE,
            (
                "hardware_readback_not_faster:"
                f"{measurement.hardware_backend}:"
                f"{measurement.software_frame_ms:.3f}>"
                f"{measurement.hardware_frame_ms:.3f}:"
                f"speedup={measurement.speedup:.3f}"
            ),
        )
    return PreviewDecodeCapability(
        PreviewDecodeBackend.HARDWARE,
        PreviewHardwareSupport.AVAILABLE,
        (
            "hardware_measured_faster:"
            f"{measurement.hardware_backend}:"
            f"{measurement.software_frame_ms:.3f}>"
            f"{measurement.hardware_frame_ms:.3f}"
        ),
        facts,
        measurement,
    )


def available_hardware_decode_devices() -> tuple[str, ...]:
    """Diagonstic list of hardware decode devices PyAV reports on this host.

    This only queries FFmpeg's device enumeration; it never opens a decoder,
    never allocates a GPU surface and never blocks Preview. A missing or
    unreadable enumeration is simply an empty tuple.
    """

    if importlib.util.find_spec("av") is None:
        return ()
    try:
        from av.codec import hwaccel
    except Exception:  # pragma: no cover - PyAV layout differences
        return ()
    try:
        names = hwaccel.hwdevices()
    except Exception:  # pragma: no cover - host without a GPU backend
        return ()
    return tuple(sorted(str(name) for name in names))


def probe_preview_decode_capability(
    facts: PreviewSourceDecodeFacts,
    *,
    measurement: PreviewDecodeMeasurement | None = None,
    hardware_enabled: bool = True,
) -> PreviewDecodeCapability:
    """Diagnostic capability probe for one source (no decoder is opened)."""

    devices = available_hardware_decode_devices()
    return select_preview_decode_backend(
        facts,
        hardware_available=bool(devices),
        measurement=measurement,
        hardware_enabled=hardware_enabled,
    )


def preview_decode_diagnostics(
    capability: PreviewDecodeCapability,
) -> dict[str, object]:
    """Flat diagnostic view for the Diagnostics runtime / perf reports."""

    if not isinstance(capability, PreviewDecodeCapability):
        raise TypeError("capability must be a PreviewDecodeCapability")
    measurement = capability.measurement
    return {
        "backend": capability.backend.value,
        "hardware_support": capability.hardware_support.value,
        "reason": capability.reason,
        "codec": capability.facts.codec,
        "bit_depth": capability.facts.bit_depth,
        "hdr": capability.facts.hdr,
        "width": capability.facts.width_pixels,
        "height": capability.facts.height_pixels,
        "platform": capability.facts.platform,
        "hardware_backend": (
            None if measurement is None else measurement.hardware_backend
        ),
        "software_frame_ms": (
            None if measurement is None else measurement.software_frame_ms
        ),
        "hardware_frame_ms": (
            None if measurement is None else measurement.hardware_frame_ms
        ),
        "hardware_speedup": None if measurement is None else measurement.speedup,
        "hardware_devices": list(available_hardware_decode_devices()),
    }


__all__ = [
    "MIN_HARDWARE_SPEEDUP",
    "PreviewDecodeBackend",
    "PreviewDecodeCapability",
    "PreviewDecodeMeasurement",
    "PreviewHardwareSupport",
    "PreviewSourceDecodeFacts",
    "available_hardware_decode_devices",
    "preview_decode_diagnostics",
    "probe_preview_decode_capability",
    "select_preview_decode_backend",
]
