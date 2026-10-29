from __future__ import annotations

from os import name as host_os_name
from pathlib import Path

from movix.core import (
    AssetStream,
    AudioStream,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    VideoStream,
)

from .errors import _media_error
from .probe import MediaProbe, ProbedStream


def local_media_path(target: LocalSemanticMediaTarget) -> Path:
    """The host path of one Core-issued local media target.

    Consumers that decode media (Preview's Qt adapter, Export's backend and the
    loudness analysis job) all need this same conversion, so it lives once in
    Media instead of in each consumer.
    """

    if not isinstance(target, LocalSemanticMediaTarget):
        raise _media_error(
            "unsupported_media_target",
            "Media decoding requires a Core-issued local target",
        )
    host_flavor = (
        MediaPathFlavor.WINDOWS if host_os_name == "nt" else MediaPathFlavor.POSIX
    )
    if target.path_flavor is not host_flavor:
        raise _media_error(
            "media_target_not_addressable",
            "The local media target belongs to another host path flavor",
        )
    return Path(target.normalized_absolute_path)


def select_bound_stream(probe: MediaProbe, stream: AssetStream) -> ProbedStream:
    """Select by the saved global binding without guessing or fallback."""
    if not isinstance(probe, MediaProbe):
        raise TypeError("probe must be a MediaProbe")
    if not isinstance(stream, (VideoStream, AudioStream)):
        raise TypeError("stream must be a Core VideoStream or AudioStream")

    binding = stream.binding
    if binding is None:
        raise _media_error(
            "media_binding_missing",
            "Core stream has no physical container binding",
            details={"stream_id": stream.id},
        )

    selected = next(
        (
            value
            for value in probe.streams
            if value.container_stream_index == binding.container_stream_index
        ),
        None,
    )
    if selected is None:
        raise _media_error(
            "media_binding_index_missing",
            "Bound global container stream index is absent",
            container_stream_index=binding.container_stream_index,
            details={"stream_id": stream.id},
        )
    if selected.kind is not binding.kind or selected.kind is not stream.kind:
        raise _media_error(
            "media_binding_kind_mismatch",
            "Physical stream kind does not match the saved binding and Core stream",
            container_stream_index=binding.container_stream_index,
            details={
                "binding_kind": binding.kind.value,
                "core_stream_kind": stream.kind.value,
                "physical_stream_kind": selected.kind.value,
                "stream_id": stream.id,
            },
        )
    if (
        binding.format_stream_id is not None
        and selected.format_stream_id != binding.format_stream_id
    ):
        raise _media_error(
            "media_binding_id_mismatch",
            "Physical format-specific stream ID does not match the saved binding",
            container_stream_index=binding.container_stream_index,
            details={
                "actual_format_stream_id": selected.format_stream_id,
                "expected_format_stream_id": binding.format_stream_id,
                "stream_id": stream.id,
            },
        )
    return selected


__all__ = ["select_bound_stream"]
