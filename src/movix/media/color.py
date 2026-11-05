"""Input color observation and the first-generation SDR color policy.

Owner: movix.media. This module owns the physical color *facts* a media file
reports (primaries, transfer, matrix, range, bit depth) and the pure policy
that turns those facts plus a persistent Core interpretation into a color
readiness decision. It never writes Project truth, never samples pixels and
never guesses BT.709: a fully specified unsupported signal is rejected, a
contradiction is rejected, and a missing field is either explicitly confirmed
by the user (bound to the media revision) or reported as an unconfirmed
assumption that both Preview and Export consume identically.

The physical normalization itself belongs to the single shared native
compositor boundary; this module only decides which matrix/range it must use.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from os import PathLike
from pathlib import Path

from movix.core import (
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    EntityId,
    VideoColorInterpretation,
)

from .errors import _media_error

__all__ = [
    "DEFAULT_SDR_ASSUMED_RANGE",
    "ColorFieldState",
    "ColorReadiness",
    "ColorReadinessState",
    "VideoColorFacts",
    "VideoColorState",
    "ColorGradeKernel",
    "color_grade_kernel",
    "default_sdr_assumed_fields",
    "qualifies_for_default_sdr_interpretation",
    "derive_color_interpretation",
    "encode_native_color_grade",
    "observe_video_color",
    "resolve_color_readiness",
    "white_balance_gains",
]

# The one documented first-generation SDR default interpretation. A source that
# reports no primaries/transfer/matrix at all is normalized as limited-range
# BT.709 by the single shared decode/composite boundary, so the same
# interpretation has to be the recorded decision instead of an unconfirmed
# assumption nobody names. Conflict, unsupported (HDR/wide-gamut/>8-bit/full
# range) and unknown observations never reach this default.
DEFAULT_SDR_ASSUMED_RANGE = ColorRange.LIMITED

# Qualification borrowed unchanged from the export `STANDARD_H264_SDR_V2`
# source color policy: an unspecified color signal is only assumed to be
# BT.709 limited for 8-bit material at or above 720p (either orientation).
# Below that, BT.601-era SD material would be silently mislabelled, so the
# explicit confirmation path stays in force.
DEFAULT_SDR_ASSUMPTION_MIN_LONG_SIDE = 1280
DEFAULT_SDR_ASSUMPTION_MIN_SHORT_SIDE = 720


class ColorFieldState(str, Enum):
    """State of one reported color metadata field."""

    UNSPECIFIED = "unspecified"
    TARGET = "target"
    CONFLICTING = "conflicting"


class VideoColorState(str, Enum):
    """Overall classification of one video Stream color observation."""

    COMPLETE_SUPPORTED = "complete_supported"
    MISSING = "missing"
    CONFLICTING = "conflicting"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


_RAW_PRIMARIES = {1: "bt709"}
_RAW_TRANSFER = {1: "bt709"}
_RAW_MATRIX = {1: "bt709"}
_RAW_RANGE = {1: ColorRange.LIMITED, 2: ColorRange.FULL}
_UNSUPPORTED_PRIMARIES = {
    5: "bt470bg",
    6: "smpte170m",
    9: "bt2020",
    11: "dci_p3",
    12: "display_p3",
}
_UNSUPPORTED_TRANSFER = {
    4: "gamma22",
    5: "gamma28",
    6: "smpte170m",
    7: "smpte240m",
    8: "linear",
    11: "iec61966-2-1",
    13: "iec61966-2-4",
    15: "bt2020_10bit",
    16: "smpte2084",
    17: "smpte428",
    18: "arib_std_b67",
}
_UNSUPPORTED_MATRIX = {
    5: "bt470bg",
    6: "smpte170m",
    7: "smpte240m",
    9: "bt2020_ncl",
    10: "bt2020_cl",
}


@dataclass(frozen=True, slots=True)
class VideoColorFacts:
    """One fresh physical color observation of a local video Stream.

    The raw integer codes are the values the container/frame reported; the
    token fields are the recognized names (None when the code was unspecified
    or unrecognized). media_size_bytes / media_modified_time_ns bind the
    observation to the physical media revision. This value is never a Project
    truth and never a user decision.
    """

    primaries: str | None
    transfer: str | None
    matrix: str | None
    range: ColorRange | None
    primaries_state: ColorFieldState
    transfer_state: ColorFieldState
    matrix_state: ColorFieldState
    range_state: ColorFieldState
    bit_depth: int | None = None
    pixel_format: str | None = None
    coded_width_pixels: int | None = None
    coded_height_pixels: int | None = None
    raw_primaries: int | None = None
    raw_transfer: int | None = None
    raw_matrix: int | None = None
    raw_range: int | None = None
    media_size_bytes: int = 0
    media_modified_time_ns: int = 0

    @property
    def missing_fields(self) -> tuple[ColorMetadataField, ...]:
        values = []
        for field, state in (
            (ColorMetadataField.PRIMARIES, self.primaries_state),
            (ColorMetadataField.TRANSFER, self.transfer_state),
            (ColorMetadataField.MATRIX, self.matrix_state),
            (ColorMetadataField.RANGE, self.range_state),
        ):
            if state is ColorFieldState.UNSPECIFIED:
                values.append(field)
        return tuple(values)

    @property
    def conflicting_fields(self) -> tuple[ColorMetadataField, ...]:
        values = []
        for field, state in (
            (ColorMetadataField.PRIMARIES, self.primaries_state),
            (ColorMetadataField.TRANSFER, self.transfer_state),
            (ColorMetadataField.MATRIX, self.matrix_state),
            (ColorMetadataField.RANGE, self.range_state),
        ):
            if state is ColorFieldState.CONFLICTING:
                values.append(field)
        return tuple(values)

    @property
    def unsupported_fields(self) -> tuple[str, ...]:
        values = []
        if self.primaries is not None and self.primaries != "bt709":
            values.append(f"primaries:{self.primaries}")
        if self.transfer is not None and self.transfer != "bt709":
            values.append(f"transfer:{self.transfer}")
        if self.matrix is not None and self.matrix != "bt709":
            values.append(f"matrix:{self.matrix}")
        if self.range is ColorRange.FULL:
            values.append("range:full")
        if self.bit_depth is not None and self.bit_depth > 8:
            values.append(f"bit_depth:{self.bit_depth}")
        return tuple(values)

    @property
    def state(self) -> VideoColorState:
        if self.conflicting_fields:
            return VideoColorState.CONFLICTING
        if self.unsupported_fields:
            return VideoColorState.UNSUPPORTED
        if self.missing_fields:
            return VideoColorState.MISSING
        return VideoColorState.COMPLETE_SUPPORTED


class ColorReadinessState(str, Enum):
    """Whether a given Stream may enter the unified Program color target."""

    READY = "ready"
    CONFIRMATION_REQUIRED = "confirmation_required"
    CONFLICT_BLOCKED = "conflict_blocked"
    UNKNOWN_BLOCKED = "unknown_blocked"
    UNSUPPORTED_BLOCKED = "unsupported_blocked"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class ColorReadiness:
    """The resolved color decision for one observed Stream.

    matrix / range are the exact normalization facts the decode path must use.
    Missing metadata without a matching persistent interpretation is never
    READY: a reliable Program consumer must block for explicit confirmation.
    """

    state: ColorReadinessState
    facts: VideoColorFacts
    interpretation: VideoColorInterpretation | None = None
    matrix: ColorMatrix | None = None
    range: ColorRange | None = None
    assumed_fields: tuple[ColorMetadataField, ...] = ()

    @property
    def is_ready(self) -> bool:
        return self.state is ColorReadinessState.READY

    @property
    def requires_confirmation(self) -> bool:
        return self.state is ColorReadinessState.CONFIRMATION_REQUIRED

    @property
    def uses_default_assumption(self) -> bool:
        """Whether the documented SDR default resolved at least one field."""

        return bool(self.assumed_fields)

    @property
    def blocking_reason(self) -> str | None:
        if self.state is ColorReadinessState.READY:
            return None
        return self.state.value


def _interpretation_resolves(
    interpretation: VideoColorInterpretation,
    field: ColorMetadataField,
) -> bool:
    """Whether this persistent interpretation resolves one missing field."""

    if interpretation.origin is not ColorInterpretationOrigin.CONFIRMED:
        return False
    return field in interpretation.confirmed_fields


def _interpretation_covers_missing_fields(
    interpretation: VideoColorInterpretation,
    facts: VideoColorFacts,
) -> bool:
    """Whether this interpretation explicitly resolves every missing field."""

    missing = facts.missing_fields
    if not missing:
        return True
    return all(
        _interpretation_resolves(interpretation, field) for field in missing
    )


def qualifies_for_default_sdr_interpretation(
    *,
    bit_depth: int | None,
    width: int | None,
    height: int | None,
) -> bool:
    """Whether this raster may use the documented SDR BT.709 default.

    The single qualification shared by Preview admission and Export's
    ``ASSUME_UNSPECIFIED_HD_BT709_LIMITED`` policy: 8-bit material at or above
    720p in either orientation. Below that, BT.601-era SD material would be
    silently mislabelled, so the explicit confirmation path stays in force.
    """

    if bit_depth is not None and bit_depth != 8:
        return False
    if width is None or height is None or width <= 0 or height <= 0:
        # Without a proven raster the default cannot be qualified.
        return False
    long_side = max(width, height)
    short_side = min(width, height)
    return (
        long_side >= DEFAULT_SDR_ASSUMPTION_MIN_LONG_SIDE
        and short_side >= DEFAULT_SDR_ASSUMPTION_MIN_SHORT_SIDE
    )


def default_sdr_assumed_fields(
    facts: VideoColorFacts,
) -> tuple[ColorMetadataField, ...]:
    """Fields the documented first-generation SDR default may resolve.

    The default interpretation is limited-range BT.709, which is exactly the
    normalization the single shared decode/composite boundary performs for
    Preview and Export. It applies only when every metadata field that the
    file omits is *absent* - never when the file reports a conflicting,
    unsupported or unclassifiable signal - and only for 8-bit material at or
    above 720p in either orientation.

    The returned fields are the reservation the caller must report: the raw
    observation keeps saying "missing", and the decision records which fields
    the default supplied.
    """

    if not isinstance(facts, VideoColorFacts):
        raise TypeError("facts must be a VideoColorFacts")
    if facts.state is not VideoColorState.MISSING:
        return ()
    missing = facts.missing_fields
    if not missing:
        return ()
    if not qualifies_for_default_sdr_interpretation(
        bit_depth=facts.bit_depth,
        width=facts.coded_width_pixels,
        height=facts.coded_height_pixels,
    ):
        return ()
    return missing


def _interpretation_matches_facts(
    interpretation: VideoColorInterpretation,
    facts: VideoColorFacts,
) -> bool:
    if (
        interpretation.source_size_bytes != facts.media_size_bytes
        or interpretation.source_modified_time_ns
        != facts.media_modified_time_ns
    ):
        return False
    if facts.primaries is not None and interpretation.primaries.value != facts.primaries:
        return False
    if facts.transfer is not None and interpretation.transfer.value != facts.transfer:
        return False
    if facts.matrix is not None and interpretation.matrix.value != facts.matrix:
        return False
    if facts.range is not None and interpretation.range is not facts.range:
        return False
    return True


def derive_color_interpretation(
    asset_id: EntityId,
    stream_id: EntityId,
    facts: VideoColorFacts,
) -> VideoColorInterpretation | None:
    """Derive the interpretation for a complete, supported observation.

    A missing or unsupported observation cannot be derived: missing needs an
    explicit user confirmation and unsupported is outside the first generation.
    """

    if facts.state is not VideoColorState.COMPLETE_SUPPORTED:
        return None
    return VideoColorInterpretation(
        asset_id=asset_id,
        stream_id=stream_id,
        primaries=ColorPrimaries(facts.primaries),
        transfer=ColorTransfer(facts.transfer),
        matrix=ColorMatrix(facts.matrix),
        range=facts.range or ColorRange.LIMITED,
        origin=ColorInterpretationOrigin.DERIVED,
        source_size_bytes=facts.media_size_bytes,
        source_modified_time_ns=facts.media_modified_time_ns,
    )


def resolve_color_readiness(
    facts: VideoColorFacts,
    interpretation: VideoColorInterpretation | None,
) -> ColorReadiness:
    """Resolve one Stream color decision from facts plus persistent intent.

    Confirming missing fields never overrides a conflict or an unsupported
    signal. An existing interpretation whose bound media revision or observed
    facts no longer match is STALE and must be re-confirmed.
    """

    if facts.state is VideoColorState.CONFLICTING:
        return ColorReadiness(
            ColorReadinessState.CONFLICT_BLOCKED,
            facts,
            interpretation=interpretation,
        )
    if facts.state is VideoColorState.UNSUPPORTED:
        return ColorReadiness(
            ColorReadinessState.UNSUPPORTED_BLOCKED,
            facts,
            interpretation=interpretation,
        )
    if facts.state is VideoColorState.UNKNOWN:
        return ColorReadiness(
            ColorReadinessState.UNKNOWN_BLOCKED,
            facts,
            interpretation=interpretation,
        )
    if interpretation is not None:
        if not _interpretation_matches_facts(interpretation, facts):
            return ColorReadiness(
                ColorReadinessState.STALE,
                facts,
                interpretation=interpretation,
            )
        unresolved = tuple(
            field
            for field in facts.missing_fields
            if not _interpretation_resolves(interpretation, field)
        )
        assumable = default_sdr_assumed_fields(facts)
        assumed = tuple(field for field in unresolved if field in assumable)
        if len(assumed) != len(unresolved):
            return ColorReadiness(
                ColorReadinessState.CONFIRMATION_REQUIRED,
                facts,
                interpretation=interpretation,
            )
        return ColorReadiness(
            ColorReadinessState.READY,
            facts,
            interpretation=interpretation,
            matrix=interpretation.matrix,
            range=interpretation.range,
            assumed_fields=assumed,
        )
    if facts.state is VideoColorState.COMPLETE_SUPPORTED:
        # A complete, supported observation is ready without a user action.
        # The caller derives and may persist the per-Stream interpretation from
        # the same facts; this pure resolver only states the decode facts.
        return ColorReadiness(
            ColorReadinessState.READY,
            facts,
            matrix=ColorMatrix(facts.matrix or "bt709"),
            range=facts.range or ColorRange.LIMITED,
        )
    assumed = default_sdr_assumed_fields(facts)
    if assumed and len(assumed) == len(facts.missing_fields):
        # Only the color metadata is missing and the material is inside the
        # supported SDR HD envelope: the documented default interpretation is
        # the decision, and it is named so Preview and Export report the same
        # thing instead of each falling back silently.
        return ColorReadiness(
            ColorReadinessState.READY,
            facts,
            matrix=ColorMatrix.BT709,
            range=DEFAULT_SDR_ASSUMED_RANGE,
            assumed_fields=assumed,
        )
    return ColorReadiness(
        ColorReadinessState.CONFIRMATION_REQUIRED,
        facts,
    )



# --- Basic grade kernel (shared by Preview and Export) ---------------------


@dataclass(frozen=True, slots=True)
class ColorGradeKernel:
    """One Clip grade resolved to the shared native kernel values.

    The kernel is derived from the exact Core ClipColorAdjustments but is not a
    second persistent truth: it carries no identity and is recomputed from
    Project values on every execution. Neutral adjustments deliberately do not
    produce a kernel, so neutral parameters keep the byte-exact previous path.
    """

    exposure_gain: float
    contrast: float
    saturation: float
    red_gain: float
    green_gain: float
    blue_gain: float


def _cct_chromaticity(kelvin: float) -> tuple[float, float]:
    """Return the CIE 1931 xy chromaticity of a black-body CCT.

    Uses the Kim et al. (2002) cubic approximation, valid for 1667 K to
    25000 K. The first generation bounds temperature to 2000-10000 K, so the
    approximation is always inside its documented validity range.
    """

    temperature = max(1667.0, min(25000.0, kelvin))
    inverse = 1.0 / temperature
    if temperature <= 4000.0:
        x = (
            -0.2661239e9 * inverse ** 3
            - 0.2343589e6 * inverse ** 2
            + 0.8776956e3 * inverse
            + 0.179910
        )
    else:
        x = (
            -3.0258469e9 * inverse ** 3
            + 2.1070379e6 * inverse ** 2
            + 0.2226347e3 * inverse
            + 0.240390
        )
    if temperature <= 2222.0:
        y = (
            -1.1063814 * x ** 3
            - 1.34811020 * x ** 2
            + 2.18555832 * x
            - 0.20219683
        )
    elif temperature <= 4000.0:
        y = (
            -0.9549476 * x ** 3
            - 1.37418593 * x ** 2
            + 2.09137015 * x
            - 0.16748867
        )
    else:
        y = (
            3.0817580 * x ** 3
            - 5.87338670 * x ** 2
            + 3.75112997 * x
            - 0.37001483
        )
    return x, y


def _xy_to_bt709_linear(x: float, y: float) -> tuple[float, float, float]:
    """Convert one CIE xy chromaticity to BT.709 linear RGB (Y = 1)."""

    if y <= 0.0:
        return 1.0, 1.0, 1.0
    big_x = x / y
    big_z = (1.0 - x - y) / y
    red = 3.2404542 * big_x - 1.5371385 - 0.4985314 * big_z
    green = -0.9692660 * big_x + 1.8760108 + 0.0415560 * big_z
    blue = 0.0556434 * big_x - 0.2040259 + 1.0572252 * big_z
    return red, green, blue


def _tinted_chromaticity(kelvin: float, tint: float) -> tuple[float, float]:
    """Apply manual tint as a CIE 1960 uv offset off the Planckian locus."""

    x, y = _cct_chromaticity(kelvin)
    denominator = -2.0 * x + 12.0 * y + 3.0
    if denominator == 0.0:
        return x, y
    u = 4.0 * x / denominator
    v = 6.0 * y / denominator
    v += (tint / 100.0) * 0.02
    denominator = 2.0 * u - 8.0 * v + 4.0
    if denominator == 0.0:
        return x, y
    return 3.0 * u / denominator, 2.0 * v / denominator


_REFERENCE_WHITE_KELVIN = 6500.0


def white_balance_gains(
    temperature_kelvin: float,
    tint: float,
) -> tuple[float, float, float]:
    """Return BT.709 RGB channel gains for one manual white balance.

    The target white point is the tinted black-body chromaticity. The gains are
    the reference 6500 K white divided by that target, normalized to preserve
    the BT.709 luminance of the reference white, so 6500 K / tint 0 is exactly
    (1, 1, 1). A lower temperature cools the image and a higher temperature
    warms it; a positive tint adds magenta.
    """

    reference = _xy_to_bt709_linear(
        *_tinted_chromaticity(_REFERENCE_WHITE_KELVIN, 0.0)
    )
    target = _xy_to_bt709_linear(
        *_tinted_chromaticity(temperature_kelvin, tint)
    )
    gains = [
        reference[index] / target[index]
        if target[index] != 0.0
        else 1.0
        for index in range(3)
    ]
    luminance = 0.2126 * gains[0] + 0.7152 * gains[1] + 0.0722 * gains[2]
    if luminance > 0.0:
        gains = [value / luminance for value in gains]
    return (gains[0], gains[1], gains[2])


def color_grade_kernel(adjustments) -> ColorGradeKernel:
    """Resolve one exact Clip grade to the shared native kernel.

    Formula: decode the BT.709 encoded value to linear light, apply the
    white-balance channel gains and the exposure gain, apply the contrast power
    around 18 percent linear grey, apply saturation around BT.709 luminance,
    then re-encode with the BT.709 inverse EOTF and round once. Preview and
    Export call this one function, so neither path can invent a second
    approximation.
    """

    from movix.core import ClipColorAdjustments

    if not isinstance(adjustments, ClipColorAdjustments):
        raise TypeError("adjustments must be a ClipColorAdjustments")
    gains = white_balance_gains(
        float(adjustments.temperature_kelvin),
        float(adjustments.tint),
    )
    return ColorGradeKernel(
        exposure_gain=2.0 ** float(adjustments.exposure_stops),
        contrast=float(adjustments.contrast),
        saturation=float(adjustments.saturation),
        red_gain=gains[0],
        green_gain=gains[1],
        blue_gain=gains[2],
    )


def encode_native_color_grade(module, adjustments):
    """Return the native grade value, or None for neutral adjustments."""

    from movix.core import ClipColorAdjustments

    if not isinstance(adjustments, ClipColorAdjustments):
        raise TypeError("adjustments must be a ClipColorAdjustments")
    if adjustments.is_neutral:
        return None
    kernel = color_grade_kernel(adjustments)
    return module.NativeColorGrade(
        kernel.exposure_gain,
        kernel.contrast,
        kernel.saturation,
        kernel.red_gain,
        kernel.green_gain,
        kernel.blue_gain,
    )


def observe_video_color(
    path: str | PathLike[str],
    container_stream_index: int,
    *,
    cancel_event: object | None = None,
) -> VideoColorFacts:
    """Read one fresh physical color observation for a bound video Stream.

    This is a read-only header/first-frame observation. It never selects a
    different Stream, never decodes the whole file and never writes Project
    truth. The caller owns the Asset/Stream identity that the observation is
    about.
    """

    if isinstance(container_stream_index, bool) or not isinstance(
        container_stream_index, int
    ) or container_stream_index < 0:
        raise _media_error(
            "media_probe_failed",
            "container_stream_index must be a non-negative integer",
            container_stream_index=container_stream_index,
        )
    media_path = Path(path)
    from ._pyav import observe_video_color_with_pyav

    return observe_video_color_with_pyav(
        media_path,
        container_stream_index,
        cancel_event=cancel_event,
    )
