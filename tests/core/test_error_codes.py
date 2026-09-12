"""Public ErrorCode contract tests for the typed Core error surface."""

from __future__ import annotations

from movix.core import CoreError, ErrorCode


def test_invalid_operation_is_a_stable_public_error_code() -> None:
    assert ErrorCode.INVALID_OPERATION.value == "invalid_operation"

    error = CoreError(
        ErrorCode.INVALID_OPERATION,
        "invalid argument combination",
        details={"reason": "missing_component"},
    )

    assert error.code is ErrorCode.INVALID_OPERATION
    assert error.message == "invalid argument combination"
    assert error.entity_id is None
    assert error.path is None
    assert error.details == {"reason": "missing_component"}


def test_error_code_values_are_unique() -> None:
    values = [code.value for code in ErrorCode]
    assert len(values) == len(set(values))


def test_invalid_operation_is_distinct_from_neighbouring_codes() -> None:
    assert ErrorCode.INVALID_OPERATION is not ErrorCode.UNSUPPORTED_OPERATION
    assert ErrorCode.INVALID_OPERATION is not ErrorCode.INVALID_CLIP
    assert ErrorCode.INVALID_OPERATION is not ErrorCode.TRACK_LOCKED
