"""Export source color policy stays a typed gate for unsupported input."""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.export import (
    ExportChromaSubsampling,
    STANDARD_H264_SDR_V1,
    STANDARD_H264_SDR_V2,
    SourceColorFieldState,
    SourceColorObservation,
    resolve_encoding_spec,
    validate_source_color,
)
from movix.export.errors import ExportBackendErrorCode
from tests.export.backend_support import make_backend_request, make_backend_project


def _spec(family):
    project, timeline_id = make_backend_project(audio_index=None)
    request = make_backend_request(project, timeline_id, Path("unused.mp4"))
    return resolve_encoding_spec(request.plan, family, __import__("movix.export", fromlist=["LIBX264_REFERENCE_V1"]).LIBX264_REFERENCE_V1)


def _observation(**values) -> SourceColorObservation:
    base = dict(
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
    base.update(values)
    return SourceColorObservation(**base)


def test_complete_supported_source_is_accepted_without_assumption() -> None:
    decision = validate_source_color(_observation(), _spec(STANDARD_H264_SDR_V1))
    assert decision.assumed_fields == ()
    assert decision.confirmed_fields == ()


def test_v1_missing_metadata_is_rejected_without_confirmation() -> None:
    observation = _observation(
        primaries=SourceColorFieldState.UNSPECIFIED,
        raw_primaries=2,
    )
    with pytest.raises(Exception) as error:
        validate_source_color(observation, _spec(STANDARD_H264_SDR_V1))
    assert (
        getattr(error.value, "code", None)
        is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED
    )


def test_v2_missing_hd_metadata_becomes_a_recorded_assumption() -> None:
    observation = _observation(
        primaries=SourceColorFieldState.UNSPECIFIED,
        raw_primaries=2,
    )
    decision = validate_source_color(observation, _spec(STANDARD_H264_SDR_V2))
    assert decision.assumed_fields == ("primaries",)
    assert decision.confirmed_fields == ()
    assert decision.assumed_bt709_limited

    untagged = _observation(
        primaries=SourceColorFieldState.UNSPECIFIED,
        transfer=SourceColorFieldState.UNSPECIFIED,
        matrix=SourceColorFieldState.UNSPECIFIED,
        range=SourceColorFieldState.UNSPECIFIED,
        dynamic_range=SourceColorFieldState.UNSPECIFIED,
        raw_primaries=2,
        raw_transfer=2,
        raw_matrix=2,
        raw_range=0,
    )
    decision = validate_source_color(untagged, _spec(STANDARD_H264_SDR_V2))
    assert decision.assumed_fields == (
        "matrix",
        "primaries",
        "range",
        "transfer",
    )


def test_v1_missing_metadata_is_accepted_only_after_confirmation() -> None:
    observation = _observation(
        primaries=SourceColorFieldState.UNSPECIFIED,
        transfer=SourceColorFieldState.UNSPECIFIED,
        raw_primaries=2,
        raw_transfer=2,
        dynamic_range=SourceColorFieldState.UNSPECIFIED,
    )
    with pytest.raises(Exception):
        validate_source_color(observation, _spec(STANDARD_H264_SDR_V1))
    decision = validate_source_color(
        observation,
        _spec(STANDARD_H264_SDR_V1),
        confirmed_missing_fields=("primaries", "transfer"),
    )
    assert decision.assumed_fields == ()
    assert decision.confirmed_fields == ("primaries", "transfer")


def test_v2_assumption_never_applies_below_hd_or_to_unsupported() -> None:
    for observation in (
        _observation(
            primaries=SourceColorFieldState.UNSPECIFIED,
            raw_primaries=2,
            width=640,
            height=360,
        ),
        _observation(
            primaries=SourceColorFieldState.UNSPECIFIED,
            raw_primaries=2,
            bit_depth=10,
        ),
        _observation(
            primaries=SourceColorFieldState.UNSPECIFIED,
            raw_primaries=2,
            chroma_subsampling=None,
        ),
    ):
        with pytest.raises(Exception) as error:
            validate_source_color(observation, _spec(STANDARD_H264_SDR_V2))
        assert (
            getattr(error.value, "code", None)
            is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED
        )


def test_v2_default_assumption_never_overrides_a_declared_hdr_signal() -> None:
    hdr = _observation(
        primaries=SourceColorFieldState.UNSPECIFIED,
        raw_primaries=2,
        transfer=SourceColorFieldState.CONFLICTING,
        raw_transfer=16,
        dynamic_range=SourceColorFieldState.CONFLICTING,
    )
    with pytest.raises(Exception):
        validate_source_color(hdr, _spec(STANDARD_H264_SDR_V2))


def test_conflicting_and_unsupported_sources_never_become_supported() -> None:
    conflicting = _observation(matrix=SourceColorFieldState.CONFLICTING)
    with pytest.raises(Exception):
        validate_source_color(conflicting, _spec(STANDARD_H264_SDR_V1))
    with pytest.raises(Exception):
        validate_source_color(conflicting, _spec(STANDARD_H264_SDR_V2))

    unknown_range = _observation(
        range=SourceColorFieldState.CONFLICTING, raw_range=3
    )
    with pytest.raises(Exception):
        validate_source_color(unknown_range, _spec(STANDARD_H264_SDR_V2))

    wide_gamut = _observation(primaries=SourceColorFieldState.CONFLICTING)
    with pytest.raises(Exception):
        validate_source_color(wide_gamut, _spec(STANDARD_H264_SDR_V2))

    deep = _observation(bit_depth=10)
    with pytest.raises(Exception):
        validate_source_color(deep, _spec(STANDARD_H264_SDR_V2))


def test_confirmation_never_overrides_conflict_or_unsupported() -> None:
    conflicting = _observation(matrix=SourceColorFieldState.CONFLICTING)
    with pytest.raises(Exception):
        validate_source_color(
            conflicting,
            _spec(STANDARD_H264_SDR_V2),
            confirmed_missing_fields=("primaries", "transfer", "matrix", "range"),
        )

    deep = _observation(bit_depth=10)
    with pytest.raises(Exception):
        validate_source_color(
            deep,
            _spec(STANDARD_H264_SDR_V2),
            confirmed_missing_fields=("primaries", "transfer", "matrix", "range"),
        )

    sd = _observation(
        primaries=SourceColorFieldState.UNSPECIFIED,
        raw_primaries=2,
        width=640,
        height=360,
    )
    decision = validate_source_color(
        sd,
        _spec(STANDARD_H264_SDR_V2),
        confirmed_missing_fields=("primaries",),
    )
    assert decision.confirmed_fields == ("primaries",)
