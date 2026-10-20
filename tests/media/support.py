from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ColorRange,
    FrameRate,
    Time,
    VideoDisplayTransform,
    VideoFrameRateMode,
)
from movix.media import (
    CadenceProbeMode,
    ColorFieldState,
    IgnoredStream,
    MediaDiagnostic,
    MediaProbe,
    ProbedAudioStream,
    ProbedVideoStream,
    VideoColorFacts,
)


def color_facts(
    *,
    size_bytes: int = 10,
    modified_time_ns: int = 20,
) -> VideoColorFacts:
    """Return one complete supported BT.709 limited fact set for model tests."""

    return VideoColorFacts(
        primaries="bt709",
        transfer="bt709",
        matrix="bt709",
        range=ColorRange.LIMITED,
        primaries_state=ColorFieldState.TARGET,
        transfer_state=ColorFieldState.TARGET,
        matrix_state=ColorFieldState.TARGET,
        range_state=ColorFieldState.TARGET,
        bit_depth=8,
        pixel_format="yuv420p",
        raw_primaries=1,
        raw_transfer=1,
        raw_matrix=1,
        raw_range=1,
        media_size_bytes=size_bytes,
        media_modified_time_ns=modified_time_ns,
    )


def make_probe(
    *,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.NONE,
) -> MediaProbe:
    return MediaProbe(
        cadence_probe_mode=cadence_probe_mode,
        streams=(
            ProbedVideoStream(
                container_stream_index=0,
                format_stream_id=11,
                duration=Time.seconds(10),
                first_presentation_time=Time.seconds(-1),
                presentation_offset=Time.zero(),
                frame_rate_mode=(
                    VideoFrameRateMode.CONSTANT
                    if cadence_probe_mode is CadenceProbeMode.FULL_SCAN
                    else VideoFrameRateMode.UNKNOWN
                ),
                frame_rate=(
                    FrameRate(30_000, 1_001)
                    if cadence_probe_mode is CadenceProbeMode.FULL_SCAN
                    else None
                ),
                display_transform=VideoDisplayTransform(90, True),
                color=color_facts(),
                time_base=Fraction(1, 90_000),
                coded_width_pixels=1_920,
                coded_height_pixels=1_080,
                pixel_aspect_ratio=Fraction(1, 1),
            ),
            ProbedAudioStream(
                container_stream_index=2,
                format_stream_id=None,
                duration=Time.seconds(11),
                first_presentation_time=Time(-28_999, 30_000),
                presentation_offset=Time(1_001, 30_000),
                sample_rate=48_000,
                time_base=Fraction(1, 48_000),
            ),
        ),
        ignored_streams=(
            IgnoredStream(
                container_stream_index=1,
                stream_type="subtitle",
                format_stream_id=12,
                reason="unsupported_stream_type",
            ),
        ),
        diagnostics=(
            MediaDiagnostic(
                code="header_frame_rate_candidates",
                message="diagnostic only",
                container_stream_index=0,
                details=(("average_rate", "30000/1001"),),
            ),
        ),
    )
