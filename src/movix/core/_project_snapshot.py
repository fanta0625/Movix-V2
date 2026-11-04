"""Canonical semantic snapshot for the sole composite ``Project`` model.

Owner: ``movix.core``. The snapshot is the canonical Core-owned semantic
representation used for revision/freshness comparison. It covers every fact a
consumer may depend on, so it includes:

* Asset facts (semantic target, baseline, confirmed streams, stream facts);
* Sequence facts including ``main_media_track_id``;
* the whole composite Timeline document, i.e. Track kind and control state,
  per Clip its ``timeline_range``, name, ``primary_element_id``, container
  metadata, and for every Element its ID, kind, ``clip_range``, ``source_range``,
  ``conform``, ``muted`` and text, **in element order**, plus every
  Timeline-owned transition (identity, kind, cut/edge reference, duration,
  alignment and Fade color).

Comparing only Clip-level fields would miss an Element edit, a reordering, a
``clip_range`` change or a mute toggle.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from ._expected_media_baseline_codec import encode_expected_media_baseline
from ._media_target import LocalSemanticMediaTarget
from ._project import Project
from ._project_document_fields import (
    _marker_document,
    _metadata_document,
    _program_settings_document,
    _stream_document,
)
from ._timeline_codec import timeline_document
from ._types import JSONValue
from .models import Asset

__all__ = (
    "PROJECT_SEMANTIC_SNAPSHOT_SCHEMA",
    "ProjectSemanticSnapshot",
    "create_cover_content_digest",
    "create_project_semantic_snapshot",
)

PROJECT_SEMANTIC_SNAPSHOT_SCHEMA = "movix.project.v0.19"


@dataclass(frozen=True, slots=True)
class ProjectSemanticSnapshot:
    """Canonical bytes plus digest of one composite Project state."""

    schema: str
    normalized_bytes: bytes
    sha256: str

    def __post_init__(self) -> None:
        if self.schema != PROJECT_SEMANTIC_SNAPSHOT_SCHEMA:
            raise ValueError("schema must be movix.project.v0.19")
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
    """Validate ``project`` and return its canonical semantic snapshot."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    project.validate()
    normalized_bytes = _normalized_bytes(
        _semantic_document(project, include_cover=True)
    )
    return ProjectSemanticSnapshot(
        schema=PROJECT_SEMANTIC_SNAPSHOT_SCHEMA,
        normalized_bytes=normalized_bytes,
        sha256=hashlib.sha256(normalized_bytes).hexdigest(),
    )


def create_cover_content_digest(project: Project) -> str:
    """Return the program-content digest a cover frame is bound to.

    The cover selection itself is excluded, so publishing or replacing a cover
    does not make that cover stale by its own act. Every other semantic fact -
    assets, Sequence settings, the whole Timeline graph and the input color
    interpretations - is included, so any later edit that can change a Program
    picture changes this digest and the cover is reported stale instead of
    silently showing an outdated picture.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    project.validate()
    return hashlib.sha256(
        _normalized_bytes(
            _semantic_document(
                project,
                include_cover=False,
                # Organization and display-only overrides cannot change a
                # Program picture, so renaming a bin or editing notes must not
                # report an already captured cover as stale. The media
                # validation evidence level is the same kind of fact: it
                # changes what consumers may do, never the decoded picture.
                include_organization=False,
                include_validation=False,
            )
        )
    ).hexdigest()


def _normalized_bytes(document: dict[str, JSONValue]) -> bytes:
    return json.dumps(
        document,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _semantic_document(
    project: Project,
    *,
    include_cover: bool,
    include_organization: bool = True,
    include_validation: bool = True,
) -> dict[str, JSONValue]:
    sequence = project.sequence
    return {
        "schema": PROJECT_SEMANTIC_SNAPSHOT_SCHEMA,
        "id": project.id,
        "name": project.name,
        "metadata": _metadata_document(project.metadata),
        "assets": [
            _semantic_asset_document(
                asset,
                include_organization=include_organization,
                include_validation=include_validation,
            )
            for asset in project.assets
        ],
        "media_bins": (
            [
                _semantic_media_bin_document(value)
                for value in project.media_bins
            ]
            if include_organization
            else []
        ),
        "sequence": {
            "id": sequence.id,
            "name": sequence.name,
            "timeline_id": sequence.timeline_id,
            "program_settings": _program_settings_document(
                sequence.program_settings
            ),
            "markers": [
                _marker_document(marker) for marker in sequence.markers
            ],
            "main_media_track_id": sequence.main_media_track_id,
            "main_caption_track_id": sequence.main_caption_track_id,
            "color_interpretations": [
                _semantic_color_interpretation(value)
                for value in sequence.color_interpretations
            ],
            "cover_frame": (
                _semantic_cover_frame(sequence.cover_frame)
                if include_cover
                else None
            ),
        },
        "timeline": timeline_document(project.timeline),
        "animation_resources": [
            _semantic_animation_resource(resource)
            for resource in project.animation_resources
        ],
    }


def _semantic_animation_resource(resource) -> dict[str, JSONValue]:
    from ._animation_sticker import AnimationResource

    if not isinstance(resource, AnimationResource):
        raise TypeError(
            "Project animation_resources contains an unsupported value"
        )
    target = resource.semantic_media_target
    return {
        "id": resource.id,
        "name": resource.name,
        "semantic_media_target": {
            "kind": "local",
            "path_flavor": target.path_flavor.value,
            "normalized_absolute_path": target.normalized_absolute_path,
        },
        "content_sha256": resource.content_sha256,
        "width": resource.width,
        "height": resource.height,
        "frame_count": resource.frame_count,
        "frame_rate": {
            "numerator": resource.frame_rate.numerator,
            "denominator": resource.frame_rate.denominator,
        },
        "format": resource.format,
    }


def _semantic_cover_frame(value) -> dict[str, JSONValue] | None:
    from ._cover_frame import SequenceCoverFrame

    if value is None:
        return None
    if not isinstance(value, SequenceCoverFrame):
        raise TypeError("Sequence cover_frame must be a SequenceCoverFrame")
    return {
        "frame": {"value": value.frame.value, "timescale": value.frame.timescale},
        "image_sha256": value.image_sha256,
        "image_width": value.image_width,
        "image_height": value.image_height,
        "content_digest": value.content_digest,
    }


def _semantic_color_interpretation(value) -> dict[str, JSONValue]:
    from ._color import VideoColorInterpretation

    if not isinstance(value, VideoColorInterpretation):
        raise TypeError(
            "Project color_interpretations contains an unsupported value"
        )
    return {
        "asset_id": value.asset_id,
        "stream_id": value.stream_id,
        "primaries": value.primaries.value,
        "transfer": value.transfer.value,
        "matrix": value.matrix.value,
        "range": value.range.value,
        "origin": value.origin.value,
        "confirmed_fields": [
            field.value for field in value.confirmed_fields
        ],
        "source_size_bytes": value.source_size_bytes,
        "source_modified_time_ns": value.source_modified_time_ns,
    }


def _semantic_asset_document(
    asset: Asset,
    *,
    include_organization: bool = True,
    include_validation: bool = True,
) -> dict[str, JSONValue]:
    target = asset.semantic_media_target
    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("Asset contains an unsupported semantic media target")
    document: dict[str, JSONValue] = {
        "id": asset.id,
        "name": asset.name,
        "semantic_media_target": {
            "kind": "local",
            "path_flavor": target.path_flavor.value,
            "normalized_absolute_path": target.normalized_absolute_path,
        },
        "expected_media_baseline": (
            None
            if asset.expected_media_baseline is None
            else encode_expected_media_baseline(asset.expected_media_baseline)
        ),
        "confirmed_stream_ids": list(asset.confirmed_stream_ids),
        "metadata": _metadata_document(asset.metadata),
        "streams": [_stream_document(stream) for stream in asset.streams],
    }
    if include_validation:
        document["validation"] = {
            "state": asset.validation.state.value,
            "declared_frame_rate": (
                None
                if asset.validation.declared_frame_rate is None
                else {
                    "numerator": asset.validation.declared_frame_rate.numerator,
                    "denominator": (
                        asset.validation.declared_frame_rate.denominator
                    ),
                }
            ),
            "failure": (
                None
                if asset.validation.failure is None
                else asset.validation.failure.value
            ),
        }
    if include_organization:
        document["media_bin_id"] = asset.media_bin_id
        document["user_metadata"] = {
            "display_name": asset.user_metadata.display_name,
            "notes": asset.user_metadata.notes,
            "tags": list(asset.user_metadata.tags),
        }
    return document


def _semantic_media_bin_document(value) -> dict[str, JSONValue]:
    from ._media_organization import MediaBin

    if not isinstance(value, MediaBin):
        raise TypeError("Project media_bins contains an unsupported value")
    return {
        "id": value.id,
        "name": value.name,
        "parent_id": value.parent_id,
    }
