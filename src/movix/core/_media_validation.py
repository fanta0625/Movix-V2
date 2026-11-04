"""Persisted media validation evidence level for one Asset.

Owner: ``movix.core``. This module owns the single closed vocabulary that tells
consumers whether an Asset's media facts are only the quick container index
(``FULL_SCAN_PENDING``), a complete verified full scan (``FULL_SCAN_READY``) or
a failed verification (``FULL_SCAN_FAILED``). It never performs I/O and never
stores observer, decoder or observation tokens: the physical revision binding
is the Asset's ``expected_media_baseline`` and observation tokens stay in the
runtime acceptance gates of the consumer that obtained them.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .errors import CoreError, ErrorCode
from .time import FrameRate


class MediaValidationState(str, Enum):
    """Evidence level of one Asset's persisted media facts."""

    FULL_SCAN_PENDING = "full_scan_pending"
    FULL_SCAN_READY = "full_scan_ready"
    FULL_SCAN_FAILED = "full_scan_failed"


class MediaValidationFailure(str, Enum):
    """Closed, durable failure tokens for ``FULL_SCAN_FAILED``."""

    LOCATION_UNSUPPORTED = "location_unsupported"
    MEDIA_FILE_MISSING = "media_file_missing"
    MEDIA_ACCESS_DENIED = "media_access_denied"
    MEDIA_NOT_FILE = "media_not_file"
    MEDIA_OPEN_FAILED = "media_open_failed"
    MEDIA_PROBE_FAILED = "media_probe_failed"
    MEDIA_DEPENDENCY_MISSING = "media_dependency_missing"
    OBSERVATION_CHANGED = "observation_changed"
    CADENCE_EVIDENCE_INCOMPLETE = "cadence_evidence_incomplete"
    BINDING_MISMATCH = "binding_mismatch"
    VALIDATION_INCOMPATIBLE_WITH_EDITS = "validation_incompatible_with_edits"


def _invalid(reason: str, message: str, *, path: str) -> None:
    raise CoreError(
        ErrorCode.INVALID_ASSET,
        message,
        path=f"validation.{path}",
        details={"reason": reason},
    )


@dataclass(frozen=True, slots=True)
class MediaValidationRecord:
    """The persisted evidence level of one Asset's media facts.

    ``declared_frame_rate`` is an unproven container/header declaration that
    only placement uses to decide source/Timeline conform. It is never a cadence
    proof: a provisional Asset's ``VideoStream`` values stay
    ``VideoFrameRateMode.UNKNOWN`` with no frame rate, and a verified Asset
    drops the declaration because its Streams then carry the proven cadence.
    """

    state: MediaValidationState = MediaValidationState.FULL_SCAN_READY
    declared_frame_rate: FrameRate | None = None
    failure: MediaValidationFailure | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.state, MediaValidationState):
            _invalid(
                "invalid_state",
                "Media validation state must be a MediaValidationState",
                path="state",
            )
        if self.declared_frame_rate is not None and not isinstance(
            self.declared_frame_rate,
            FrameRate,
        ):
            _invalid(
                "invalid_declared_frame_rate",
                "Media validation declared_frame_rate must be a FrameRate or None",
                path="declared_frame_rate",
            )
        if self.failure is not None and not isinstance(
            self.failure,
            MediaValidationFailure,
        ):
            _invalid(
                "invalid_failure",
                "Media validation failure must be a MediaValidationFailure or None",
                path="failure",
            )
        if self.state is MediaValidationState.FULL_SCAN_FAILED:
            if self.failure is None:
                _invalid(
                    "missing_failure",
                    "A failed media validation requires a failure token",
                    path="failure",
                )
        elif self.failure is not None:
            _invalid(
                "unexpected_failure",
                "Only a failed media validation may carry a failure token",
                path="failure",
            )
        if (
            self.state is MediaValidationState.FULL_SCAN_READY
            and self.declared_frame_rate is not None
        ):
            _invalid(
                "verified_declares_rate",
                "A verified media validation cannot carry a declared frame rate",
                path="declared_frame_rate",
            )

    @property
    def is_full_scan_ready(self) -> bool:
        return self.state is MediaValidationState.FULL_SCAN_READY

    @classmethod
    def pending(
        cls,
        declared_frame_rate: FrameRate | None = None,
    ) -> MediaValidationRecord:
        return cls(
            MediaValidationState.FULL_SCAN_PENDING,
            declared_frame_rate=declared_frame_rate,
        )

    @classmethod
    def ready(cls) -> MediaValidationRecord:
        return cls()

    @classmethod
    def failed(
        cls,
        failure: MediaValidationFailure,
        *,
        declared_frame_rate: FrameRate | None = None,
    ) -> MediaValidationRecord:
        return cls(
            MediaValidationState.FULL_SCAN_FAILED,
            declared_frame_rate=declared_frame_rate,
            failure=failure,
        )


__all__ = (
    "MediaValidationFailure",
    "MediaValidationRecord",
    "MediaValidationState",
)
