"""Explainable proxy trigger policy for one source (import-time prediction).

Owner: ``movix.media``. This module decides **whether** a video source is worth
a runtime proxy. It never decides *what* to encode (that is
:func:`movix.media.proxy.plan_proxy_spec`) and it never touches the Project:
the decision is a runtime prediction with explicit reasons, unknown inputs and a
policy version, so a Media Panel row, a diagnostic dump and a test can all show
why a source was or was not proxied.

The prediction is deliberately not "is this standard 4K". A real 3840x2088
screen recording is not standard UHD and was previously not proxied at all,
while a small 10-bit HEVC file can be harder to decode than a large H.264 one.
Three independent loads drive the answer:

* **spatial load** - coded pixels relative to the UHD reference raster;
* **temporal load** - pixels per second relative to UHD at 30 fps; the declared
  frame rate is a *hint* from the import header, and a hint is never recorded as
  proven cadence (``frame_rate_proven`` is false for a quick observation);
* **decode complexity and capability** - codec, bit depth, chroma subsampling,
  HDR transfer, and the one capability fact the Preview backend already measures
  (a measured hardware speedup). A platform that merely *claims* to support a
  codec never lowers the risk; only a measured speedup does.

Unknown codec, unknown bit depth, unknown chroma, unknown frame rate and unknown
decode capability are recorded as unknowns and conservatively count against
"this source is certainly light". The thresholds are first-version engineering
bounds owned here (see :class:`ProxyTriggerPolicy` for the reasoning and the
replacement condition), not an industry standard and not a performance claim.

A source predicted as lightweight can still be proxied later: real playback
feedback is evaluated by ``movix.app.proxy_feedback`` and reaches the same
scheduler through ``movix.app.proxy_policy``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

PROXY_TRIGGER_POLICY_VERSION = 1
"""Version of the prediction rules below.

Bumping this version changes what the product predicts; it does not invalidate
an already generated proxy (that is the generator version), but it must be
recorded with every decision so a stale prediction is never mistaken for the
current one.
"""

UHD_REFERENCE_WIDTH = 3840
UHD_REFERENCE_HEIGHT = 2160
UHD_REFERENCE_PIXELS = UHD_REFERENCE_WIDTH * UHD_REFERENCE_HEIGHT
"""UHD-class reference raster used to express both loads as dimensionless ratios.

A ratio, not a gate: 3840x2088 (8 017 920 px) is 0.966 of this raster, while
DCI 4096x2160 is 1.067 and a 1440p frame is 0.444.
"""

REFERENCE_FRAME_RATE = 30
REFERENCE_PIXEL_RATE = UHD_REFERENCE_PIXELS * REFERENCE_FRAME_RATE

LOW_COMPLEXITY_CODECS = frozenset(
    {"h264", "avc1", "prores", "dnxhd", "mjpeg", "png", "qtrle"}
)
"""Codecs whose decoder is proven cheap enough to skip a proxy on their own.

H.264 is the first-version measured software decode path (see
``movix.media.preview_capability``); the intra-only codecs decode one frame per
seek without a long GOP, which is exactly what a proxy would otherwise fix.
"""

HIGH_COMPLEXITY_CODECS = frozenset({"hevc", "h265", "av1", "vp9", "vp8"})
"""Codecs treated as expensive without a measured capability fact.

They are *risk*, not a verdict: a measured hardware speedup removes the risk for
that exact source, and an unknown capability never pretends they are cheap.
"""

HDR_TRANSFERS = frozenset({"smpte2084", "arib-std-b67"})
"""Transfers that imply high-bit-depth, more expensive decode and gradients."""

CHROMA_420 = frozenset({"4:2:0", "420"})


class ProxyMode(str, Enum):
    """Closed, session-only per-asset proxy policy of one consumer."""

    AUTO = "auto"
    FORCE = "force"
    OFF = "off"


class ProxyTriggerReason(str, Enum):
    """Why the trigger policy reached its decision (stable diagnostics token)."""

    SPATIAL_LOAD = "spatial_load"
    PIXEL_THROUGHPUT = "pixel_throughput"
    DECODE_FORMAT_RISK = "decode_format_risk"
    UNKNOWN_FRAME_RATE = "unknown_frame_rate"
    UNKNOWN_DECODE_FACTS = "unknown_decode_facts"
    HARDWARE_DECODE_MEASURED_BENEFIT = "hardware_decode_measured_benefit"
    LIGHTWEIGHT_SOURCE = "lightweight_source"
    USER_FORCE = "user_force"
    USER_OFF = "user_off"
    # A retry of a generation that already failed. It is a distinct typed
    # reason so diagnostics never claim the user switched the policy mode.
    USER_RETRY = "user_retry"
    SUSTAINED_OVER_BUDGET = "sustained_over_budget"
    SLOW_SEEK = "slow_seek"


@dataclass(frozen=True, slots=True)
class ProxyTriggerPolicy:
    """First-version thresholds of the import-time prediction.

    Each bound is a ratio of an existing engineering reference instead of a list
    of known resolutions or a per-machine constant:

    * ``high_spatial_load`` 9/10 - UHD-class spatial work (a 3840x2088 recording
      is 0.97, a 3840x2160 frame is 1.0). Selected as the smallest round bound
      that covers real non-standard UHD sensor crops without also covering
      2880x1620-class media (0.35).
    * ``medium_spatial_load`` 2/5 - 1440p-class and above (2560x1440 is 0.44).
      Medium load alone is not enough: it needs a temporal or decode-fact risk.
    * ``high_throughput_load`` 3/4 - about 186 Mpx/s. Chosen because UHD at 30 fps
      is 249 Mpx/s, 1440p at 60 fps is 221 Mpx/s and 1080p at 120 fps is
      249 Mpx/s, while 1080p at 30 fps is 62 Mpx/s (0.25).
    * ``moderate_throughput_load`` 1/2 - about 124 Mpx/s, i.e. 1080p at 60 fps.
      It only raises a medium-spatial source, or confirms an unknown frame rate.
    * ``hardware_speedup_threshold`` 11/10 - the same measured speedup the
      Preview backend decision already requires (``MIN_HARDWARE_SPEEDUP``), so
      proxy policy and decode backend never disagree about "hardware helps".

Replacement condition: these bounds are replaced when real playback feedback
data (``movix.app.proxy_feedback``) or measured decode capabilities show a
systematic false positive/negative. The runtime feedback path exists precisely
because these are predictions, not proof.
    """

    version: int = PROXY_TRIGGER_POLICY_VERSION
    high_spatial_load: Fraction = Fraction(9, 10)
    medium_spatial_load: Fraction = Fraction(2, 5)
    high_throughput_load: Fraction = Fraction(3, 4)
    moderate_throughput_load: Fraction = Fraction(1, 2)
    hardware_speedup_threshold: Fraction = Fraction(11, 10)

    def __post_init__(self) -> None:
        if isinstance(self.version, bool) or not isinstance(self.version, int):
            raise TypeError("version must be an integer")
        if self.version < 1:
            raise ValueError("version must be positive")
        for name in (
            "high_spatial_load",
            "medium_spatial_load",
            "high_throughput_load",
            "moderate_throughput_load",
            "hardware_speedup_threshold",
        ):
            value = getattr(self, name)
            if not isinstance(value, Fraction) or isinstance(value, bool):
                raise TypeError(f"{name} must be an exact Fraction")
            if value <= 0:
                raise ValueError(f"{name} must be positive")
        if self.medium_spatial_load >= self.high_spatial_load:
            raise ValueError("medium spatial load must be below the high bound")
        if self.moderate_throughput_load >= self.high_throughput_load:
            raise ValueError(
                "moderate throughput load must be below the high bound"
            )


DEFAULT_PROXY_TRIGGER_POLICY = ProxyTriggerPolicy()


@dataclass(frozen=True, slots=True)
class ProxySourceFacts:
    """Header-level source facts a proxy prediction may legitimately use.

    Everything here comes from the quick import observation (or an already
    recorded media observation); nothing requires a full-file scan, a decode
    benchmark, or a new Project field. ``declared_frame_rate`` is the container
    hint and ``frame_rate_proven`` says whether cadence was actually proven -
    a quick observation never proves it, so the value stays a risk hint.

    ``bit_depth``/``chroma_subsampling``/``codec`` may be unknown; unknown is an
    explicit state, not an assumption of "cheap".
    """

    coded_width: int
    coded_height: int
    declared_frame_rate: Fraction | None = None
    frame_rate_proven: bool = False
    pixel_aspect_ratio: Fraction = Fraction(1)
    rotation_degrees_cw: int = 0
    codec: str | None = None
    bit_depth: int | None = None
    chroma_subsampling: str | None = None
    color_transfer: str | None = None
    hardware_decode_available: bool | None = None
    measured_hardware_speedup: Fraction | None = None

    def __post_init__(self) -> None:
        for name in ("coded_width", "coded_height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        if self.declared_frame_rate is not None and (
            not isinstance(self.declared_frame_rate, Fraction)
            or isinstance(self.declared_frame_rate, bool)
        ):
            raise TypeError("declared_frame_rate must be an exact Fraction")
        if not isinstance(self.frame_rate_proven, bool):
            raise TypeError("frame_rate_proven must be a boolean")
        if not isinstance(self.pixel_aspect_ratio, Fraction) or isinstance(
            self.pixel_aspect_ratio, bool
        ):
            raise TypeError("pixel_aspect_ratio must be an exact Fraction")
        if self.pixel_aspect_ratio <= 0:
            raise ValueError("pixel_aspect_ratio must be positive")
        if self.rotation_degrees_cw not in (0, 90, 180, 270):
            raise ValueError("display rotation must be 0, 90, 180 or 270")
        for name in ("codec", "chroma_subsampling", "color_transfer"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a string or None")
        if self.bit_depth is not None:
            if isinstance(self.bit_depth, bool) or not isinstance(
                self.bit_depth, int
            ):
                raise TypeError("bit_depth must be an integer or None")
            if self.bit_depth < 1:
                raise ValueError("bit_depth must be positive")
        if self.hardware_decode_available is not None and not isinstance(
            self.hardware_decode_available, bool
        ):
            raise TypeError("hardware_decode_available must be a boolean or None")
        if self.measured_hardware_speedup is not None:
            if not isinstance(
                self.measured_hardware_speedup, Fraction
            ) or isinstance(self.measured_hardware_speedup, bool):
                raise TypeError(
                    "measured_hardware_speedup must be an exact Fraction or None"
                )
            if self.measured_hardware_speedup <= 0:
                raise ValueError("measured_hardware_speedup must be positive")

    @property
    def pixels(self) -> int:
        return self.coded_width * self.coded_height


@dataclass(frozen=True, slots=True)
class ProxyTriggerDecision:
    """The explainable prediction for one source and one consumer mode."""

    mode: ProxyMode
    generate: bool
    reasons: tuple[ProxyTriggerReason, ...]
    unknowns: tuple[str, ...]
    policy_version: int
    pixels: int
    pixels_per_second: int | None = None
    spatial_load: Fraction | None = None
    throughput_load: Fraction | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.mode, ProxyMode):
            raise TypeError("mode must be a ProxyMode")
        if not isinstance(self.generate, bool):
            raise TypeError("generate must be a boolean")
        if not self.reasons:
            raise ValueError("a trigger decision carries at least one reason")
        if any(not isinstance(reason, ProxyTriggerReason) for reason in self.reasons):
            raise TypeError("reasons must be ProxyTriggerReason values")
        if any(not isinstance(item, str) or not item for item in self.unknowns):
            raise TypeError("unknowns must be non-empty tokens")
        if self.generate is True and self.reasons == (
            ProxyTriggerReason.LIGHTWEIGHT_SOURCE,
        ):
            raise ValueError("a lightweight source is not proxied")

    def has_reason(self, reason: ProxyTriggerReason) -> bool:
        return reason in self.reasons


def evaluate_proxy_trigger(
    facts: ProxySourceFacts,
    *,
    mode: ProxyMode = ProxyMode.AUTO,
    policy: ProxyTriggerPolicy = DEFAULT_PROXY_TRIGGER_POLICY,
) -> ProxyTriggerDecision:
    """Predict whether one source is worth a proxy, with explicit reasons."""

    if not isinstance(facts, ProxySourceFacts):
        raise TypeError("facts must be ProxySourceFacts")
    if not isinstance(mode, ProxyMode):
        raise TypeError("mode must be a ProxyMode")
    if not isinstance(policy, ProxyTriggerPolicy):
        raise TypeError("policy must be a ProxyTriggerPolicy")

    pixels = facts.pixels
    spatial_load = Fraction(pixels, UHD_REFERENCE_PIXELS)
    declared = facts.declared_frame_rate
    pixels_per_second = (
        None
        if declared is None
        else int(Fraction(pixels) * declared)
    )
    throughput_load = (
        None
        if pixels_per_second is None
        else Fraction(pixels_per_second, REFERENCE_PIXEL_RATE)
    )
    unknowns = _unknowns(facts)
    reasons: list[ProxyTriggerReason] = []

    hardware_measured = (
        facts.measured_hardware_speedup is not None
        and facts.measured_hardware_speedup >= policy.hardware_speedup_threshold
    )
    format_risk = _decode_format_risk(facts, spatial_load, policy)
    if hardware_measured and ProxyTriggerReason.DECODE_FORMAT_RISK in format_risk:
        # A measured speedup is the only capability fact that lowers risk; it
        # stays visible in the reasons so the decision is auditable.
        format_risk = tuple(
            reason
            for reason in format_risk
            if reason is not ProxyTriggerReason.DECODE_FORMAT_RISK
        )
        if not format_risk:
            reasons.append(ProxyTriggerReason.HARDWARE_DECODE_MEASURED_BENEFIT)

    if mode is ProxyMode.OFF:
        return _decision(
            mode,
            False,
            (ProxyTriggerReason.USER_OFF,),
            unknowns,
            policy,
            pixels,
            pixels_per_second,
            spatial_load,
            throughput_load,
        )
    if mode is ProxyMode.FORCE:
        return _decision(
            mode,
            True,
            (ProxyTriggerReason.USER_FORCE, *format_risk),
            unknowns,
            policy,
            pixels,
            pixels_per_second,
            spatial_load,
            throughput_load,
        )

    generate = False
    if spatial_load >= policy.high_spatial_load:
        generate = True
        reasons.append(ProxyTriggerReason.SPATIAL_LOAD)
    elif throughput_load is not None and (
        throughput_load >= policy.high_throughput_load
    ):
        generate = True
        reasons.append(ProxyTriggerReason.PIXEL_THROUGHPUT)
    elif format_risk:
        generate = True
        reasons.extend(format_risk)
    elif spatial_load >= policy.medium_spatial_load:
        if throughput_load is None:
            generate = True
            reasons.append(ProxyTriggerReason.UNKNOWN_FRAME_RATE)
        elif throughput_load >= policy.moderate_throughput_load:
            generate = True
            reasons.append(ProxyTriggerReason.PIXEL_THROUGHPUT)
    if not reasons and unknowns:
        # No load or complexity reason fired, but a missing fact means this is
        # not *proven* lightweight: an unknown codec, bit depth, chroma or frame
        # rate is reported as such instead of being called cheap.
        if any(
            item in unknowns
            for item in ("codec", "bit_depth", "chroma_subsampling")
        ):
            reasons.append(ProxyTriggerReason.UNKNOWN_DECODE_FACTS)
        elif "frame_rate" in unknowns:
            reasons.append(ProxyTriggerReason.UNKNOWN_FRAME_RATE)
    if not reasons:
        reasons.append(ProxyTriggerReason.LIGHTWEIGHT_SOURCE)
    return _decision(
        mode,
        generate,
        tuple(reasons),
        unknowns,
        policy,
        pixels,
        pixels_per_second,
        spatial_load,
        throughput_load,
    )


def _decision(
    mode: ProxyMode,
    generate: bool,
    reasons: tuple[ProxyTriggerReason, ...],
    unknowns: tuple[str, ...],
    policy: ProxyTriggerPolicy,
    pixels: int,
    pixels_per_second: int | None,
    spatial_load: Fraction,
    throughput_load: Fraction | None,
) -> ProxyTriggerDecision:
    return ProxyTriggerDecision(
        mode=mode,
        generate=generate,
        reasons=reasons,
        unknowns=unknowns,
        policy_version=policy.version,
        pixels=pixels,
        pixels_per_second=pixels_per_second,
        spatial_load=spatial_load,
        throughput_load=throughput_load,
    )


def _unknowns(facts: ProxySourceFacts) -> tuple[str, ...]:
    unknowns: list[str] = []
    if facts.codec is None:
        unknowns.append("codec")
    if facts.bit_depth is None:
        unknowns.append("bit_depth")
    if facts.chroma_subsampling is None:
        unknowns.append("chroma_subsampling")
    if facts.declared_frame_rate is None:
        unknowns.append("frame_rate")
    elif not facts.frame_rate_proven:
        unknowns.append("frame_rate_cadence")
    if facts.hardware_decode_available is None:
        unknowns.append("decode_capability")
    elif facts.measured_hardware_speedup is None:
        unknowns.append("decode_capability_benefit")
    return tuple(unknowns)


def _decode_format_risk(
    facts: ProxySourceFacts,
    spatial_load: Fraction,
    policy: ProxyTriggerPolicy,
) -> tuple[ProxyTriggerReason, ...]:
    """Decode complexity/capability risk, or an explicit unknown for it."""

    reasons: list[ProxyTriggerReason] = []
    codec = None if facts.codec is None else facts.codec.lower()
    high_bit_depth = facts.bit_depth is not None and facts.bit_depth > 8
    unusual_chroma = (
        facts.chroma_subsampling is not None
        and facts.chroma_subsampling.lower() not in CHROMA_420
    )
    hdr = (
        facts.color_transfer is not None
        and facts.color_transfer.lower() in HDR_TRANSFERS
    )
    if codec in HIGH_COMPLEXITY_CODECS or high_bit_depth or unusual_chroma or hdr:
        reasons.append(ProxyTriggerReason.DECODE_FORMAT_RISK)
    elif codec is not None and codec not in LOW_COMPLEXITY_CODECS:
        # Known but unclassified decoders are not proven cheap either.
        if spatial_load >= policy.medium_spatial_load:
            reasons.append(ProxyTriggerReason.DECODE_FORMAT_RISK)
    elif codec is None and spatial_load >= policy.medium_spatial_load:
        reasons.append(ProxyTriggerReason.UNKNOWN_DECODE_FACTS)
    return tuple(reasons)


__all__ = [
    "CHROMA_420",
    "DEFAULT_PROXY_TRIGGER_POLICY",
    "HDR_TRANSFERS",
    "HIGH_COMPLEXITY_CODECS",
    "LOW_COMPLEXITY_CODECS",
    "PROXY_TRIGGER_POLICY_VERSION",
    "REFERENCE_FRAME_RATE",
    "REFERENCE_PIXEL_RATE",
    "UHD_REFERENCE_HEIGHT",
    "UHD_REFERENCE_PIXELS",
    "UHD_REFERENCE_WIDTH",
    "ProxyMode",
    "ProxySourceFacts",
    "ProxyTriggerDecision",
    "ProxyTriggerPolicy",
    "ProxyTriggerReason",
    "evaluate_proxy_trigger",
]
