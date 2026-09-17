"""Shared media sample delivery vocabulary for real ``movix.media`` owners.

Representative thumbnails and Timeline filmstrip samples both resolve one
bound physical video stream to one frame at one accepted presentation time.
They share this closed state/lifecycle vocabulary so neither consumer has to
reinterpret decoder failures, and so the leaf can rely on one set of tokens.
"""

from __future__ import annotations

from enum import Enum


class MediaSampleState(str, Enum):
    """Closed presentation state for one media frame sample."""

    LOADING = "loading"
    READY = "ready"
    AUDIO_ONLY = "audio_only"
    NO_REPRESENTATIVE_STREAM = "no_representative_stream"
    OFFLINE = "offline"
    CHANGED = "changed"
    UNBOUND = "unbound"
    BINDING_MISMATCH = "binding_mismatch"
    UNSUPPORTED = "unsupported"
    DECODE_FAILURE = "decode_failure"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


class MediaSampleLifecycle(str, Enum):
    """Delivery lifecycle owned by a bounded media sample service."""

    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


def state_for_media_error(code: str) -> MediaSampleState:
    """Map one typed media error code to its honest sample state."""

    if code in {
        "media_file_missing",
        "media_access_denied",
        "media_not_file",
        "media_target_not_addressable",
    }:
        return MediaSampleState.OFFLINE
    if code in {"media_revision_changed", "media_stream_fact_changed"}:
        return MediaSampleState.CHANGED
    if code in {
        "media_binding_index_missing",
        "media_binding_kind_mismatch",
        "media_binding_id_mismatch",
        "media_binding_mismatch",
    }:
        return MediaSampleState.BINDING_MISMATCH
    if code in {
        "media_dependency_missing",
        "unsupported_display_transform",
        "media_timing_unavailable",
    }:
        return MediaSampleState.UNSUPPORTED
    return MediaSampleState.DECODE_FAILURE


__all__ = [
    "MediaSampleLifecycle",
    "MediaSampleState",
    "state_for_media_error",
]
