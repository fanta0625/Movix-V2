from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import LocalSemanticMediaTarget
from movix.media import qualifies_for_default_sdr_interpretation

from .errors import ExportBackendErrorCode, ExportPhase, _export_backend_error
from .models import ExportChromaSubsampling
from .profiles import SourceColorPolicy
from .resolving import ResolvedEncodingSpec


MAX_SOURCE_PIXEL_ASPECT = 16
"""Largest source pixel aspect ratio the export renderer normalizes to square.

The source envelope policy accepts a real anamorphic source within this range
because the display transform/fit resolves the source display extent and then
normalizes the output to the square-pixel `OutputColorContract`; it is not a
licence to emit a non-square output.
"""


class SourceColorFieldState(str, Enum):
    UNSPECIFIED = "unspecified"
    TARGET = "target"
    CONFLICTING = "conflicting"


@dataclass(frozen=True, slots=True)
class SourceColorObservation:
    dynamic_range: SourceColorFieldState
    primaries: SourceColorFieldState
    transfer: SourceColorFieldState
    matrix: SourceColorFieldState
    range: SourceColorFieldState
    sample_aspect_ratio_numerator: int | None
    sample_aspect_ratio_denominator: int | None
    width: int
    height: int
    bit_depth: int | None
    chroma_subsampling: ExportChromaSubsampling | None
    pixel_format: str
    raw_primaries: int | None = None
    raw_transfer: int | None = None
    raw_matrix: int | None = None
    raw_range: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.pixel_format, str) or not self.pixel_format:
            raise ValueError("SourceColorObservation pixel_format must be non-empty")
        for field, value in (
            ("dynamic_range", self.dynamic_range),
            ("primaries", self.primaries),
            ("transfer", self.transfer),
            ("matrix", self.matrix),
            ("range", self.range),
        ):
            if not isinstance(value, SourceColorFieldState):
                raise TypeError(f"{field} must be a SourceColorFieldState")
        for field, value in (
            ("sample_aspect_ratio_numerator", self.sample_aspect_ratio_numerator),
            ("sample_aspect_ratio_denominator", self.sample_aspect_ratio_denominator),
            ("width", self.width),
            ("height", self.height),
            ("bit_depth", self.bit_depth),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                raise ValueError(f"{field} must be positive or None")
        if self.chroma_subsampling is not None and not isinstance(
            self.chroma_subsampling,
            ExportChromaSubsampling,
        ):
            raise TypeError(
                "chroma_subsampling must be ExportChromaSubsampling or None"
            )
        for field, value in (
            ("raw_primaries", self.raw_primaries),
            ("raw_transfer", self.raw_transfer),
            ("raw_matrix", self.raw_matrix),
            ("raw_range", self.raw_range),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value < 0
            ):
                raise ValueError(f"{field} must be non-negative or None")


@dataclass(frozen=True, slots=True)
class SourceColorDecision:
    assumed_fields: tuple[str, ...] = ()
    confirmed_fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        allowed = {"primaries", "transfer", "matrix", "range"}
        assumed = tuple(self.assumed_fields)
        confirmed = tuple(self.confirmed_fields)
        if any(field not in allowed for field in assumed + confirmed):
            raise ValueError("SourceColorDecision contains an unsupported field")
        if set(assumed) & set(confirmed):
            raise ValueError(
                "SourceColorDecision cannot assume and confirm the same field"
            )
        object.__setattr__(self, "assumed_fields", tuple(sorted(set(assumed))))
        object.__setattr__(
            self, "confirmed_fields", tuple(sorted(set(confirmed)))
        )

    @property
    def assumed_bt709_limited(self) -> bool:
        return bool(self.assumed_fields)


@dataclass(frozen=True, slots=True)
class SourceColorAssumption:
    code: str
    asset_id: str
    core_stream_id: str
    media_target: LocalSemanticMediaTarget
    assumed_fields: tuple[str, ...]
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.code != "assumed_bt709_limited":
            raise ValueError("SourceColorAssumption code is unsupported")
        for field, value in (
            ("asset_id", self.asset_id),
            ("core_stream_id", self.core_stream_id),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field} must be non-empty")
        if not isinstance(self.media_target, LocalSemanticMediaTarget):
            raise TypeError("media_target must be a LocalSemanticMediaTarget")
        decision = SourceColorDecision(self.assumed_fields)
        if not decision.assumed_bt709_limited:
            raise ValueError("SourceColorAssumption requires assumed fields")
        object.__setattr__(self, "assumed_fields", decision.assumed_fields)
        for field, value in (("width", self.width), ("height", self.height)):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field} must be positive")


@dataclass(frozen=True, slots=True)
class VideoFrameDescriptor:
    frame_index: int
    pts: int
    duration: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.frame_index, bool)
            or not isinstance(self.frame_index, int)
            or self.frame_index < 0
        ):
            raise ValueError("frame_index must be non-negative")
        if self.pts != self.frame_index:
            raise ValueError("video PTS must equal frame_index")
        if self.duration != 1:
            raise ValueError("video frame duration must be one tick")


@dataclass(frozen=True, slots=True)
class AudioBlockDescriptor:
    start_sample: int
    sample_count: int

    def __post_init__(self) -> None:
        for field, value in (
            ("start_sample", self.start_sample),
            ("sample_count", self.sample_count),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field} must be non-negative")

    @property
    def end_sample(self) -> int:
        return self.start_sample + self.sample_count


@dataclass(slots=True)
class _AudioBlockPartitionValidator:
    expected_sample_count: int
    cursor: int = 0

    def __post_init__(self) -> None:
        if (
            isinstance(self.expected_sample_count, bool)
            or not isinstance(self.expected_sample_count, int)
            or self.expected_sample_count < 0
        ):
            raise ValueError("expected_sample_count must be non-negative")

    def accept(self, block: AudioBlockDescriptor) -> None:
        if block.start_sample != self.cursor:
            raise _export_backend_error(
                ExportBackendErrorCode.TIMESTAMP_VIOLATION,
                "Audio blocks must be contiguous on the absolute sample grid",
                ExportPhase.RENDER,
                details={
                    "expected_start": self.cursor,
                    "actual_start": block.start_sample,
                },
            )
        self.cursor = block.end_sample

    def finish(self) -> None:
        if self.cursor != self.expected_sample_count:
            raise _export_backend_error(
                ExportBackendErrorCode.FRAME_COUNT_MISMATCH,
                "Audio blocks do not cover the ExportPlan sample count",
                ExportPhase.RENDER,
                details={
                    "expected": self.expected_sample_count,
                    "actual": self.cursor,
                },
            )


def _source_pixel_aspect_supported(observation: SourceColorObservation) -> bool:
    """True when the renderer can normalize this source pixel aspect ratio.

    A missing fact is the explicit square-pixel normalization used elsewhere.
    An explicit ratio is accepted only when it is positive and within the
    bounded anamorphic range the fit step can normalize to square output.
    """

    numerator = observation.sample_aspect_ratio_numerator
    denominator = observation.sample_aspect_ratio_denominator
    if numerator is None or denominator is None:
        return True
    if numerator <= 0 or denominator <= 0:
        return False
    ratio = Fraction(numerator, denominator)
    return Fraction(1, MAX_SOURCE_PIXEL_ASPECT) <= ratio <= MAX_SOURCE_PIXEL_ASPECT


def _default_sdr_assumption_applies(
    observation: SourceColorObservation,
    fields: dict[str, SourceColorFieldState],
) -> bool:
    """Whether the documented SDR BT.709 default may resolve this source.

    Qualification is the one `STANDARD_H264_SDR_V2` already declares: 8-bit
    4:2:0 at or above 720p in either orientation, with a bounded pixel aspect
    ratio. A field the file actually reports must already be the SDR target; an
    explicit HDR/wide-gamut/10-bit signal is outside the source envelope and is
    never assumed to be SDR.
    """

    if not any(
        value is SourceColorFieldState.UNSPECIFIED for value in fields.values()
    ):
        return False
    if any(
        value
        not in {
            SourceColorFieldState.UNSPECIFIED,
            SourceColorFieldState.TARGET,
        }
        for value in (*fields.values(), observation.dynamic_range)
    ):
        return False
    if observation.chroma_subsampling is not ExportChromaSubsampling.YUV420:
        return False
    if not _source_pixel_aspect_supported(observation):
        return False
    return qualifies_for_default_sdr_interpretation(
        bit_depth=observation.bit_depth,
        width=observation.width,
        height=observation.height,
    )


def validate_source_color(
    observation: SourceColorObservation,
    spec: ResolvedEncodingSpec,
    *,
    confirmed_missing_fields: tuple[str, ...] = (),
) -> SourceColorDecision:
    """Validate one source against declared or explicitly confirmed facts.

    The encoding profile never authorizes an unconfirmed missing field. A
    missing field is accepted only when the user's persisted interpretation
    confirms it; conflict and unsupported signals always fail.
    """

    if not isinstance(observation, SourceColorObservation):
        raise TypeError("observation must be a SourceColorObservation")
    if not isinstance(spec, ResolvedEncodingSpec):
        raise TypeError("spec must be a ResolvedEncodingSpec")
    confirmed = frozenset(confirmed_missing_fields)
    if any(not isinstance(field, str) for field in confirmed):
        raise TypeError("confirmed_missing_fields must contain strings")
    allowed = {"primaries", "transfer", "matrix", "range"}
    if confirmed - allowed:
        raise ValueError("confirmed_missing_fields contains an unknown field")
    envelope_supported = (
        _source_pixel_aspect_supported(observation)
        and observation.bit_depth == 8
        and observation.chroma_subsampling is ExportChromaSubsampling.YUV420
    )
    fields = {
        "primaries": observation.primaries,
        "transfer": observation.transfer,
        "matrix": observation.matrix,
        "range": observation.range,
    }
    has_conflict = (
        observation.dynamic_range is SourceColorFieldState.CONFLICTING
        or any(value is SourceColorFieldState.CONFLICTING for value in fields.values())
    )
    missing_fields = tuple(
        field
        for field, value in fields.items()
        if value is SourceColorFieldState.UNSPECIFIED
    )
    fully_declared_target = (
        observation.dynamic_range is SourceColorFieldState.TARGET
        and all(value is SourceColorFieldState.TARGET for value in fields.values())
    )
    dynamic_range_resolved = (
        observation.dynamic_range is SourceColorFieldState.TARGET
        or (
            observation.dynamic_range is SourceColorFieldState.UNSPECIFIED
            and (
                observation.transfer is SourceColorFieldState.TARGET
                or "transfer" in confirmed
            )
        )
    )
    all_missing_confirmed = (
        not has_conflict
        and dynamic_range_resolved
        and all(field in confirmed for field in missing_fields)
    )
    # `ASSUME_UNSPECIFIED_HD_BT709_LIMITED` is the documented default
    # interpretation: an 8-bit 4:2:0 source at or above 720p that declares
    # nothing at all is normalized as BT.709 limited by the same shared
    # boundary Preview uses, and the decision is recorded as an assumption in
    # the receipt instead of pretending the file declared it.
    assumable = (
        spec.source_color_policy
        is SourceColorPolicy.ASSUME_UNSPECIFIED_HD_BT709_LIMITED
        and envelope_supported
        and not has_conflict
        and not fully_declared_target
        and _default_sdr_assumption_applies(observation, fields)
    )
    if envelope_supported and (
        (fully_declared_target and dynamic_range_resolved)
        or all_missing_confirmed
    ):
        return SourceColorDecision(
            assumed_fields=(),
            confirmed_fields=tuple(sorted(missing_fields)),
        )
    if assumable:
        return SourceColorDecision(
            assumed_fields=tuple(sorted(missing_fields)),
            confirmed_fields=(),
        )
    raise _export_backend_error(
        ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED,
        "Source color metadata is outside the explicit profile policy",
        ExportPhase.PREFLIGHT,
        details={
            "source_color_policy": spec.source_color_policy.value,
            "dynamic_range": observation.dynamic_range.value,
            "primaries": observation.primaries.value,
            "transfer": observation.transfer.value,
            "matrix": observation.matrix.value,
            "range": observation.range.value,
            "sample_aspect_ratio_numerator": (
                observation.sample_aspect_ratio_numerator
            ),
            "sample_aspect_ratio_denominator": (
                observation.sample_aspect_ratio_denominator
            ),
            "width": observation.width,
            "height": observation.height,
            "bit_depth": observation.bit_depth,
            "chroma_subsampling": observation.chroma_subsampling,
            "pixel_format": observation.pixel_format,
            "raw_primaries": observation.raw_primaries,
            "raw_transfer": observation.raw_transfer,
            "raw_matrix": observation.raw_matrix,
            "raw_range": observation.raw_range,
        },
    )


def validate_audio_block_partition(
    blocks: Iterable[AudioBlockDescriptor],
    *,
    expected_sample_count: int,
) -> None:
    validator = _AudioBlockPartitionValidator(expected_sample_count)
    for block in blocks:
        validator.accept(block)
    validator.finish()


__all__ = [
    "AudioBlockDescriptor",
    "SourceColorAssumption",
    "SourceColorDecision",
    "SourceColorFieldState",
    "SourceColorObservation",
    "VideoFrameDescriptor",
    "validate_audio_block_partition",
    "validate_source_color",
]
