from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction

from ._expected_media_baseline_codec import encode_expected_media_baseline
from ._media_target import LocalSemanticMediaTarget
from ._sequence_marker import SequenceMarker
from ._target_project import Project
from ._types import JSONValue, Metadata
from .models import (
    AVClipLink,
    Asset,
    AssetStream,
    ContainerStreamBinding,
    MediaClip,
    TextClip,
    Track,
    VideoStream,
)
from .time import FrameRate, Time, TimeRange


# The snapshot keeps the existing value label while its document is now a
# Core-owned semantic representation rather than a Project JSON document.
_PROJECT_SEMANTIC_SNAPSHOT_SCHEMA = "movix.project.v0.3"


@dataclass(frozen=True, slots=True)
class ProjectSemanticSnapshot:
    schema: str
    normalized_bytes: bytes
    sha256: str

    def __post_init__(self) -> None:
        if self.schema != _PROJECT_SEMANTIC_SNAPSHOT_SCHEMA:
            raise ValueError("schema must be movix.project.v0.3")
        if not isinstance(self.normalized_bytes, bytes):
            raise TypeError("normalized_bytes must be bytes")
        if not isinstance(self.sha256, str):
            raise TypeError("sha256 must be a string")
        expected = hashlib.sha256(self.normalized_bytes).hexdigest()
        if self.sha256 != expected:
            raise ValueError("sha256 must match normalized_bytes")


def create_project_semantic_snapshot(
    project: Project,
) -> ProjectSemanticSnapshot:
    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    project.validate()
    normalized_bytes = json.dumps(
        _project_semantic_document(project),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return ProjectSemanticSnapshot(
        schema=_PROJECT_SEMANTIC_SNAPSHOT_SCHEMA,
        normalized_bytes=normalized_bytes,
        sha256=hashlib.sha256(normalized_bytes).hexdigest(),
    )


def _project_semantic_document(project: Project) -> dict[str, JSONValue]:
    settings = project.sequence.program_settings
    canvas = settings.canvas
    return {
        "schema": _PROJECT_SEMANTIC_SNAPSHOT_SCHEMA,
        "id": project.id,
        "name": project.name,
        "metadata": _metadata_document(project.metadata),
        "assets": [_asset_document(asset) for asset in project.assets],
        "sequence": {
            "id": project.sequence.id,
            "name": project.sequence.name,
            "timeline_id": project.sequence.timeline_id,
            "program_settings": {
                "edit_rate": _rate_document(settings.edit_rate),
                "canvas": {
                    "width_pixels": canvas.width_pixels,
                    "height_pixels": canvas.height_pixels,
                    "pixel_aspect_ratio": _fraction_document(
                        canvas.pixel_aspect_ratio
                    ),
                },
            },
            "markers": [
                _marker_document(marker)
                for marker in project.sequence.markers
            ],
            "main_video_track_id": project.sequence.main_video_track_id,
        },
        "timeline": {
            "id": project.timeline.id,
            "name": project.timeline.name,
            "metadata": _metadata_document(project.timeline.metadata),
            "tracks": [_track_document(track) for track in project.timeline.tracks],
            "av_clip_links": [
                _link_document(link) for link in project.timeline.av_clip_links
            ],
        },
    }


def _marker_document(marker: SequenceMarker) -> dict[str, JSONValue]:
    return {
        "id": marker.id,
        "time": _time_document(marker.time),
        "name": marker.name,
        "color": marker.color.value,
    }


def _asset_document(asset: Asset) -> dict[str, JSONValue]:
    return {
        "id": asset.id,
        "name": asset.name,
        "semantic_media_target": _target_document(asset),
        "expected_media_baseline": (
            None
            if asset.expected_media_baseline is None
            else encode_expected_media_baseline(asset.expected_media_baseline)
        ),
        "confirmed_stream_ids": list(asset.confirmed_stream_ids),
        "metadata": _metadata_document(asset.metadata),
        "streams": [_stream_document(stream) for stream in asset.streams],
    }


def _target_document(asset: Asset) -> dict[str, JSONValue]:
    target = asset.semantic_media_target
    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("Asset contains an unsupported semantic media target")
    return {
        "kind": "local",
        "path_flavor": target.path_flavor.value,
        "normalized_absolute_path": target.normalized_absolute_path,
    }


def _stream_document(stream: AssetStream) -> dict[str, JSONValue]:
    result: dict[str, JSONValue] = {
        "kind": stream.kind.value,
        "id": stream.id,
        "duration": _optional_time_document(stream.duration),
        "presentation_offset": _time_document(stream.presentation_offset),
    }
    if isinstance(stream, VideoStream):
        result["frame_rate_mode"] = stream.frame_rate_mode.value
        result["frame_rate"] = _optional_rate_document(stream.frame_rate)
        result["display_transform"] = {
            "rotation_degrees_cw": stream.display_transform.rotation_degrees_cw,
            "mirrored_horizontally": stream.display_transform.mirrored_horizontally,
        }
    else:
        result["sample_rate"] = stream.sample_rate
    result["binding"] = _binding_document(stream.binding)
    result["metadata"] = _metadata_document(stream.metadata)
    return result


def _binding_document(
    binding: ContainerStreamBinding | None,
) -> dict[str, JSONValue] | None:
    if binding is None:
        return None
    return {
        "type": "container_stream",
        "container_stream_index": binding.container_stream_index,
        "kind": binding.kind.value,
        "format_stream_id": binding.format_stream_id,
    }


def _track_document(track: Track) -> dict[str, JSONValue]:
    return {
        "id": track.id,
        "name": track.name,
        "kind": track.kind.value,
        "locked": track.locked,
        "sync_locked": track.sync_locked,
        "muted": track.muted,
        "soloed": track.soloed,
        "metadata": _metadata_document(track.metadata),
        "items": [_item_document(item) for item in track.items],
    }


def _item_document(item: MediaClip | TextClip) -> dict[str, JSONValue]:
    if isinstance(item, MediaClip):
        return {
            "type": "media",
            "id": item.id,
            "name": item.name,
            "asset_id": item.asset_id,
            "stream_id": item.stream_id,
            "source_range": _range_document(item.source_range),
            "timeline_range": _range_document(item.timeline_range),
            "conform": item.conform.value,
            "muted": item.muted,
            "metadata": _metadata_document(item.metadata),
        }
    return {
        "type": "text",
        "id": item.id,
        "name": item.name,
        "text": item.text,
        "timeline_range": _range_document(item.timeline_range),
        "metadata": _metadata_document(item.metadata),
    }


def _link_document(link: AVClipLink) -> dict[str, JSONValue]:
    return {
        "id": link.id,
        "video_clip_id": link.video_clip_id,
        "audio_clip_id": link.audio_clip_id,
    }


def _time_document(value: Time) -> dict[str, JSONValue]:
    return {"value": value.value, "timescale": value.timescale}


def _optional_time_document(value: Time | None) -> dict[str, JSONValue] | None:
    return None if value is None else _time_document(value)


def _rate_document(value: FrameRate) -> dict[str, JSONValue]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _optional_rate_document(value: FrameRate | None) -> dict[str, JSONValue] | None:
    return None if value is None else _rate_document(value)


def _fraction_document(value: Fraction) -> dict[str, JSONValue]:
    return {
        "numerator": value.numerator,
        "denominator": value.denominator,
    }


def _range_document(value: TimeRange) -> dict[str, JSONValue]:
    return {
        "start": _time_document(value.start),
        "duration": _time_document(value.duration),
    }


def _metadata_document(value: Metadata) -> dict[str, JSONValue]:
    return {key: _sorted_json(value[key]) for key in sorted(value)}


def _sorted_json(value: JSONValue) -> JSONValue:
    if isinstance(value, Mapping):
        return {key: _sorted_json(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_sorted_json(item) for item in value]
    return deepcopy(value)
