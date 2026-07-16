from __future__ import annotations

from enum import Enum
from typing import Protocol

from .models import (
    ObservedSourceStream,
    SourceMediaRevision,
    SourceRevisionContext,
    SourceRevisionRequest,
    SourceRevisionSignature,
)


class SourceRevisionComparison(str, Enum):
    MATCH = "match"
    CHANGED = "changed"


class SourceRevisionObserver(Protocol):
    """I/O port implemented by an export backend outside the pure plan layer."""

    def observe(
        self,
        request: SourceRevisionRequest,
        *,
        context: SourceRevisionContext,
    ) -> SourceMediaRevision:
        ...


def source_revision_signature(
    revision: SourceMediaRevision,
    *,
    request: SourceRevisionRequest,
) -> SourceRevisionSignature:
    """Return a canonical selected-stream signature without observation time."""
    if not isinstance(revision, SourceMediaRevision):
        raise TypeError("revision must be a SourceMediaRevision")
    if not isinstance(request, SourceRevisionRequest):
        raise TypeError("request must be a SourceRevisionRequest")

    expected = {
        (stream.asset_id, stream.core_stream_id) for stream in request.streams
    }
    observed: dict[tuple[str, str], ObservedSourceStream] = {}
    for stream in revision.streams:
        identity = (stream.asset_id, stream.core_stream_id)
        if identity in observed:
            raise ValueError(
                "SourceMediaRevision contains duplicate selected stream observation"
            )
        observed[identity] = stream

    actual = set(observed)
    if actual != expected:
        missing = sorted(expected - actual)
        unexpected = sorted(actual - expected)
        raise ValueError(
            "SourceMediaRevision must contain exactly one observation for each "
            f"selected stream; missing={missing!r}, unexpected={unexpected!r}"
        )

    return SourceRevisionSignature(
        job_id=revision.job_id,
        uri=revision.uri,
        canonical_path=revision.canonical_path,
        file_identity=revision.file_identity,
        size_bytes=revision.size_bytes,
        modified_time_ns=revision.modified_time_ns,
        streams=tuple(observed[identity] for identity in sorted(observed)),
    )


def compare_source_revisions(
    baseline: SourceMediaRevision,
    current: SourceMediaRevision,
    *,
    request: SourceRevisionRequest,
) -> SourceRevisionComparison:
    """Compare two observations from one job; observed_at_ns is diagnostic only."""
    baseline_signature = source_revision_signature(baseline, request=request)
    current_signature = source_revision_signature(current, request=request)
    if baseline_signature == current_signature:
        return SourceRevisionComparison.MATCH
    return SourceRevisionComparison.CHANGED


__all__ = [
    "SourceRevisionComparison",
    "SourceRevisionObserver",
    "compare_source_revisions",
    "source_revision_signature",
]
