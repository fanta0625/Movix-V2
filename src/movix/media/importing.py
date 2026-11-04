from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from pathlib import Path

from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    EntityId,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    Metadata,
    Project,
    SemanticMediaTarget,
    VideoStream,
)
from movix.core._project import Project

from .errors import _media_error
from .probe import MediaProbe, ProbedAudioStream, ProbedVideoStream
from .validation import import_media_validation


def local_media_target(path: str | os.PathLike[str]) -> LocalSemanticMediaTarget:
    """The Core semantic target for one admitted local media file.

    The single owner of "local path -> Core target" conversion. The path is
    stored as the normalized absolute location with forward slashes and the path
    flavor of the host that recorded it, so an admitted media file keeps a
    portable identity instead of a platform-specific string.
    """

    resolved = Path(path)
    if not resolved.is_absolute():
        raise _media_error(
            "media_not_file",
            "Admitted local media must be an absolute path",
        )
    normalized = str(resolved).replace("\\", "/")
    flavor = (
        MediaPathFlavor.WINDOWS
        if resolved.drive or os.name == "nt"
        else MediaPathFlavor.POSIX
    )
    return LocalSemanticMediaTarget(flavor, normalized)


def import_probed_asset(
    project: Project | Project,
    probe: MediaProbe,
    *,
    asset_id: EntityId,
    name: str,
    semantic_media_target: SemanticMediaTarget,
    stream_ids: Mapping[int, EntityId] | None = None,
    expected_media_baseline: ExpectedMediaBaseline | None = None,
    confirmed_stream_ids: Sequence[EntityId] | None = None,
    metadata: Metadata | None = None,
    media_bin_id: EntityId | None = None,
) -> Asset:
    """Construct every Core stream, then atomically add exactly one Asset.

    ``media_bin_id`` is the Media Panel browse target the user had selected when
    the import review started. It is only an organization default: Core rejects
    an unknown bin, so a bin deleted during the review rejects the import
    instead of filing the Asset somewhere unintended.

    The persisted media validation evidence level is derived from the probe:
    a quick (``CadenceProbeMode.NONE``) index commits ``FULL_SCAN_PENDING`` with
    unknown Stream cadence and the declared header rate as an unproven hint; a
    complete ``FULL_SCAN`` commits ``FULL_SCAN_READY``.
    """
    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(probe, MediaProbe):
        raise TypeError("probe must be a MediaProbe")

    requested_ids = _validate_stream_ids(probe, stream_ids)
    streams = []
    for probed_stream in probe.streams:
        index = probed_stream.container_stream_index
        binding = ContainerStreamBinding(
            container_stream_index=index,
            kind=probed_stream.kind,
            format_stream_id=probed_stream.format_stream_id,
        )
        if isinstance(probed_stream, ProbedVideoStream):
            stream_id = requested_ids.get(index, f"video-stream-{index}")
            streams.append(
                VideoStream(
                    id=stream_id,
                    duration=probed_stream.duration,
                    frame_rate=probed_stream.frame_rate,
                    presentation_offset=probed_stream.presentation_offset,
                    frame_rate_mode=probed_stream.frame_rate_mode,
                    display_transform=probed_stream.display_transform,
                    binding=binding,
                )
            )
        elif isinstance(probed_stream, ProbedAudioStream):
            stream_id = requested_ids.get(index, f"audio-stream-{index}")
            streams.append(
                AudioStream(
                    id=stream_id,
                    duration=probed_stream.duration,
                    sample_rate=probed_stream.sample_rate,
                    presentation_offset=probed_stream.presentation_offset,
                    binding=binding,
                )
            )
        else:  # MediaProbe validates the closed union; keep failure atomic.
            raise TypeError("unsupported probed stream")

    return project.add_asset(
        asset_id=asset_id,
        name=name,
        semantic_media_target=semantic_media_target,
        streams=tuple(streams),
        expected_media_baseline=expected_media_baseline,
        confirmed_stream_ids=confirmed_stream_ids,
        metadata=metadata,
        media_bin_id=media_bin_id,
        validation=import_media_validation(probe),
    )


def _validate_stream_ids(
    probe: MediaProbe,
    stream_ids: Mapping[int, EntityId] | None,
) -> dict[int, EntityId]:
    if stream_ids is None:
        return {}
    if not isinstance(stream_ids, Mapping):
        raise _media_error(
            "media_stream_selection_required",
            "stream_ids must map global container indexes to Core stream IDs",
        )

    valid_indexes = {stream.container_stream_index for stream in probe.streams}
    resolved: dict[int, EntityId] = {}
    for index, stream_id in stream_ids.items():
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            raise _media_error(
                "media_stream_selection_required",
                "stream_ids keys must be non-negative global container indexes",
                details={"container_stream_index": index},
            )
        if index not in valid_indexes:
            raise _media_error(
                "media_stream_selection_required",
                "stream_ids contains an index absent from the supported probe streams",
                container_stream_index=index,
            )
        resolved[index] = stream_id
    return resolved


__all__ = ["import_probed_asset", "local_media_target"]
