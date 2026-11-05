"""Shared Program color admission: fresh facts plus persistent interpretation."""

from __future__ import annotations

from dataclasses import replace

import pytest

import movix.preflight as preflight
from movix.core import (
    ColorInterpretationOrigin,
    ColorMetadataField,
    ContainerStreamBinding,
    StreamKind,
    VideoColorInterpretation,
)
from movix.media import (
    ColorFieldState,
    ObservedVideoStreamColor,
    VideoColorFacts,
)
from tests.media.support import color_facts
from tests.preflight.test_evidence_matrix import _asset, _program, _request


def _bound_program():
    return _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))


def _missing_facts(
    *,
    size_bytes: int = 10,
    modified_time_ns: int = 20,
) -> VideoColorFacts:
    return VideoColorFacts(
        primaries=None,
        transfer=None,
        matrix=None,
        range=None,
        primaries_state=ColorFieldState.UNSPECIFIED,
        transfer_state=ColorFieldState.UNSPECIFIED,
        matrix_state=ColorFieldState.UNSPECIFIED,
        range_state=ColorFieldState.UNSPECIFIED,
        bit_depth=8,
        pixel_format="yuv420p",
        raw_primaries=2,
        raw_transfer=2,
        raw_matrix=2,
        raw_range=0,
        media_size_bytes=size_bytes,
        media_modified_time_ns=modified_time_ns,
    )


def _unsupported_facts() -> VideoColorFacts:
    return replace(
        color_facts(),
        primaries="bt2020",
        primaries_state=ColorFieldState.TARGET,
        raw_primaries=9,
    )


def _conflict_facts() -> VideoColorFacts:
    return replace(
        color_facts(),
        primaries=None,
        primaries_state=ColorFieldState.CONFLICTING,
    )


def _interpretation(
    *,
    origin: ColorInterpretationOrigin = ColorInterpretationOrigin.CONFIRMED,
    confirmed_fields=(),
    size_bytes: int = 10,
    modified_time_ns: int = 20,
) -> VideoColorInterpretation:
    return VideoColorInterpretation(
        "asset-1",
        "video-1",
        origin=origin,
        confirmed_fields=tuple(
            ColorMetadataField(field) for field in confirmed_fields
        ),
        source_size_bytes=size_bytes,
        source_modified_time_ns=modified_time_ns,
    )


def _with_interpretation(program, interpretation):
    dependency = program.source_dependencies[0]
    return replace(
        program,
        source_dependencies=(
            replace(
                dependency,
                color_interpretation=interpretation,
            ),
        ),
    )


def _with_facts(program, facts: VideoColorFacts):
    asset = _asset(program)
    observation = replace(
        asset.observation,
        video_color=(
            ObservedVideoStreamColor(
                program.source_dependencies[0].binding.container_stream_index,
                program.source_dependencies[0].binding.format_stream_id,
                facts,
            ),
        ),
    )
    return _request(program, asset=replace(asset, observation=observation))


def _missing_hd_facts(**values) -> VideoColorFacts:
    return replace(
        _missing_facts(**values),
        pixel_format="yuv420p",
        coded_width_pixels=3_840,
        coded_height_pixels=2_088,
    )


def test_missing_hd_sdr_metadata_is_ready_without_confirmation() -> None:
    program = _bound_program()
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(program, _missing_hd_facts())
    )
    assert isinstance(result, preflight.ProgramPreflightReady)


def test_default_interpretation_never_admits_a_conflict_or_hdr() -> None:
    conflict = preflight.evaluate_program_consumer_preflight(
        _with_facts(_bound_program(), replace(
            _conflict_facts(),
            coded_width_pixels=3_840,
            coded_height_pixels=2_088,
        ))
    )
    assert isinstance(conflict, preflight.ProgramPreflightBlocked)
    assert conflict.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_CONFLICT
    )

    hdr = preflight.evaluate_program_consumer_preflight(
        _with_facts(_bound_program(), replace(
            color_facts(),
            transfer="smpte2084",
            transfer_state=ColorFieldState.TARGET,
            raw_transfer=16,
            coded_width_pixels=3_840,
            coded_height_pixels=2_088,
        ))
    )
    assert isinstance(hdr, preflight.ProgramPreflightBlocked)
    assert hdr.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_UNSUPPORTED
    )


def test_missing_blocks_preview_until_confirmed() -> None:
    blocked = preflight.evaluate_program_consumer_preflight(
        _with_facts(_bound_program(), _missing_facts())
    )
    assert isinstance(blocked, preflight.ProgramPreflightBlocked)
    assert blocked.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED
    )

    interpretation = _interpretation(
        confirmed_fields=("primaries", "transfer", "matrix", "range")
    )
    ready = preflight.evaluate_program_consumer_preflight(
        _with_facts(
            _with_interpretation(_bound_program(), interpretation),
            _missing_facts(),
        )
    )
    assert isinstance(ready, preflight.ProgramPreflightReady)


def test_complete_supported_source_is_ready_without_an_interpretation() -> None:
    program = _bound_program()
    result = preflight.evaluate_program_consumer_preflight(_with_facts(
        program, color_facts()
    ))
    assert isinstance(result, preflight.ProgramPreflightReady)


def test_missing_source_requires_confirmation() -> None:
    program = _bound_program()
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(program, _missing_facts())
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    issue = result.issues[0]
    assert isinstance(issue, preflight.ProgramPreflightColorIssue)
    assert issue.code is (
        preflight.ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED
    )
    assert (
        preflight.ProgramMediaRecoveryAction.CHECK_INPUT_COLOR
        in result.recovery_actions
    )


def test_explicit_confirmation_resolves_missing_fields() -> None:
    program = _bound_program()
    interpretation = _interpretation(
        confirmed_fields=(
            "primaries",
            "transfer",
            "matrix",
            "range",
        )
    )
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(
            _with_interpretation(program, interpretation),
            _missing_facts(),
        )
    )
    assert isinstance(result, preflight.ProgramPreflightReady)


def test_derived_interpretation_cannot_authorize_missing_fields() -> None:
    program = _with_interpretation(
        _bound_program(),
        _interpretation(origin=ColorInterpretationOrigin.DERIVED),
    )
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(program, _missing_facts())
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED
    )


def test_partial_confirmation_cannot_authorize_remaining_missing_fields() -> None:
    program = _with_interpretation(
        _bound_program(),
        _interpretation(confirmed_fields=("primaries",)),
    )
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(program, _missing_facts())
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED
    )


def test_confirmed_interpretation_with_old_revision_is_stale() -> None:
    program = _with_interpretation(
        _bound_program(),
        _interpretation(
            confirmed_fields=("primaries",),
            size_bytes=11,
        ),
    )
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(program, _missing_facts())
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_STALE
    )


def test_confirmation_cannot_override_a_conflict() -> None:
    program = _with_interpretation(
        _bound_program(),
        _interpretation(
            confirmed_fields=("primaries", "transfer", "matrix", "range")
        ),
    )
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(program, _conflict_facts())
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_CONFLICT
    )


def test_confirmation_cannot_override_an_unsupported_signal() -> None:
    program = _with_interpretation(
        _bound_program(),
        _interpretation(
            confirmed_fields=("primaries", "transfer", "matrix", "range")
        ),
    )
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(program, _unsupported_facts())
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_UNSUPPORTED
    )


def test_absent_fresh_color_evidence_blocks_as_unknown() -> None:
    program = _bound_program()
    asset = _asset(program)
    observation = replace(asset.observation, video_color=())
    result = preflight.evaluate_program_consumer_preflight(
        _request(program, asset=replace(asset, observation=observation))
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_UNKNOWN
    )


def test_binding_format_change_blocks_even_with_a_confirmed_interpretation() -> None:
    program = _with_interpretation(
        _bound_program(),
        _interpretation(
            confirmed_fields=("primaries", "transfer", "matrix", "range")
        ),
    )
    asset = _asset(program)
    observation = replace(
        asset.observation,
        video_color=(
            ObservedVideoStreamColor(0, 99, _missing_facts()),
        ),
    )
    result = preflight.evaluate_program_consumer_preflight(
        _request(program, asset=replace(asset, observation=observation))
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_BINDING_MISMATCH
    )


def test_facts_revision_must_match_the_observed_baseline() -> None:
    program = _bound_program()
    result = preflight.evaluate_program_consumer_preflight(
        _with_facts(program, _missing_facts(size_bytes=999))
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is (
        preflight.ProgramPreflightBlockedCode.COLOR_STALE
    )
