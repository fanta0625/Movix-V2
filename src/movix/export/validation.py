from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .errors import ExportBackendErrorCode, ExportPhase, _export_backend_error
from .models import (
    ExportColorMatrix,
    ExportColorPrimaries,
    ExportColorRange,
    ExportColorTransfer,
    ExportDynamicRange,
)
from .resolving import ResolvedEncodingSpec


@dataclass(frozen=True, slots=True)
class SourceColorObservation:
    dynamic_range: ExportDynamicRange | None
    primaries: ExportColorPrimaries | None
    transfer: ExportColorTransfer | None
    matrix: ExportColorMatrix | None
    range: ExportColorRange | None
    sample_aspect_ratio_numerator: int | None
    sample_aspect_ratio_denominator: int | None
    bit_depth: int | None
    pixel_format: str

    def __post_init__(self) -> None:
        if not isinstance(self.pixel_format, str) or not self.pixel_format:
            raise ValueError("SourceColorObservation pixel_format must be non-empty")
        for field, value in (
            ("sample_aspect_ratio_numerator", self.sample_aspect_ratio_numerator),
            ("sample_aspect_ratio_denominator", self.sample_aspect_ratio_denominator),
            ("bit_depth", self.bit_depth),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                raise ValueError(f"{field} must be positive or None")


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


def validate_source_color(
    observation: SourceColorObservation,
    spec: ResolvedEncodingSpec,
) -> None:
    if not isinstance(observation, SourceColorObservation):
        raise TypeError("observation must be a SourceColorObservation")
    if not isinstance(spec, ResolvedEncodingSpec):
        raise TypeError("spec must be a ResolvedEncodingSpec")
    supported = (
        observation.dynamic_range is ExportDynamicRange.SDR
        and observation.primaries is ExportColorPrimaries.BT709
        and observation.transfer is ExportColorTransfer.BT709
        and observation.matrix is ExportColorMatrix.BT709
        and observation.range is ExportColorRange.LIMITED
        and observation.sample_aspect_ratio_numerator == 1
        and observation.sample_aspect_ratio_denominator == 1
        and observation.bit_depth == 8
    )
    if not supported:
        raise _export_backend_error(
            ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED,
            "Source color metadata cannot be safely normalized by v0.11.2",
            ExportPhase.PREFLIGHT,
            details={
                "dynamic_range": observation.dynamic_range,
                "primaries": observation.primaries,
                "transfer": observation.transfer,
                "matrix": observation.matrix,
                "range": observation.range,
                "sample_aspect_ratio_numerator": (
                    observation.sample_aspect_ratio_numerator
                ),
                "sample_aspect_ratio_denominator": (
                    observation.sample_aspect_ratio_denominator
                ),
                "bit_depth": observation.bit_depth,
                "pixel_format": observation.pixel_format,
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
    "SourceColorObservation",
    "VideoFrameDescriptor",
    "validate_audio_block_partition",
    "validate_source_color",
]
