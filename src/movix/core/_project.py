"""Target composite ``Project`` aggregate (``OPEN-087``).

Owner: ``movix.core``. This module owns the staged target Project aggregate:
one ``Sequence`` referencing exactly one ``Timeline`` graph,
plus the Asset set both the linked-A/V and the composite model share. It is the
assembly point that makes the composite Clip/graph/codec usable as a Project
instead of loose value objects, and it is where the three validations that need
the whole aggregate meet:

* ``sequence.timeline_id`` resolves to the exact graph;
* ``sequence.main_media_track_id`` resolves to a Media Track of that graph;
* every media Element resolves to an existing Asset/Stream and satisfies the
  per-element source bounds, conform and frame-alignment rules
  (:func:`~movix.core._clip.validate_clip_media_bindings`).

Status: **production aggregate.** ``movix.core`` exposes this ``Project`` as
the sole product aggregate; the v0.4 ``Project``, the ``TrackKind`` switch and
the ``MediaClip``/``TextClip``/``AVClipLink`` model are deleted.

Wiring chain: this module is the production consumer of
``_timeline`` and ``_timeline_codec``; its consumers are ``_timeline_editor``
(Core edit primitives), ``movix.editing``, the semantic snapshot and the
product reader/writer.

``ProgramSettings``, ``ProgramCanvas``, ``SequenceMarker`` and ``Asset`` are
model-independent and are reused verbatim: edit rate, canvas, markers and media
facts do not change with the Clip/Element cutover, so there is no second owner
for them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ._animation_sticker import (
    AnimationResource,
    AnimationStickerObject,
    validate_animation_resource_references,
)
from ._caption import validate_caption_cues_against_program
from ._clip import validate_clip_media_bindings
from ._color import VideoColorInterpretation
from ._cover_frame import SequenceCoverFrame
from ._media_organization import (
    AssetUserMetadata,
    MediaBin,
    media_bin_subtree_ids,
    validate_media_bins,
)
from ._timeline import Timeline
from ._sequence_marker import SequenceMarker
from ._sequence_program import (
    ProgramSettings,
    _validate_sequence_markers,
)
from ._types import EntityId, Metadata
from ._validation import metadata_snapshot, validate_entity_id, validate_metadata
from .errors import CoreError, ErrorCode
from ._media_validation import MediaValidationRecord
from .models import Asset, VideoStream

if TYPE_CHECKING:
    from ._timeline_editor import TimelineEditor

__all__ = (
    "Project",
    "Sequence",
)


@dataclass(frozen=True, slots=True, init=False)
class Sequence:
    """Product Sequence owning the main Media and main Caption Track ids."""

    id: EntityId
    name: str
    timeline_id: EntityId
    program_settings: ProgramSettings
    markers: tuple[SequenceMarker, ...]
    main_media_track_id: EntityId | None
    main_caption_track_id: EntityId | None
    color_interpretations: tuple[VideoColorInterpretation, ...]
    cover_frame: SequenceCoverFrame | None

    def __init__(
        self,
        id: EntityId,
        name: str,
        timeline_id: EntityId,
        program_settings: ProgramSettings,
        markers: Sequence[SequenceMarker] = (),
        main_media_track_id: EntityId | None = None,
        color_interpretations: Sequence[VideoColorInterpretation] = (),
        main_caption_track_id: EntityId | None = None,
        cover_frame: SequenceCoverFrame | None = None,
    ) -> None:
        sequence_id = validate_entity_id(id)
        resolved_timeline_id = validate_entity_id(timeline_id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Sequence name must be a string",
                entity_id=sequence_id,
                path=f"sequences.{sequence_id}.name",
                details={"name": repr(name)},
            )
        if not isinstance(program_settings, ProgramSettings):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Sequence program_settings must be ProgramSettings",
                entity_id=sequence_id,
                path=f"sequences.{sequence_id}.program_settings",
                details={"program_settings": repr(program_settings)},
            )
        object.__setattr__(self, "id", sequence_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "timeline_id", resolved_timeline_id)
        object.__setattr__(self, "program_settings", program_settings)
        if main_media_track_id is not None:
            main_media_track_id = validate_entity_id(main_media_track_id)
        object.__setattr__(self, "main_media_track_id", main_media_track_id)
        if main_caption_track_id is not None:
            main_caption_track_id = validate_entity_id(main_caption_track_id)
        object.__setattr__(
            self, "main_caption_track_id", main_caption_track_id
        )
        object.__setattr__(
            self,
            "markers",
            _validate_sequence_markers(
                sequence_id=sequence_id,
                markers=tuple(markers),
                program_settings=program_settings,
            ),
        )
        object.__setattr__(
            self,
            "color_interpretations",
            _validate_color_interpretations(tuple(color_interpretations)),
        )
        if cover_frame is not None and not isinstance(
            cover_frame, SequenceCoverFrame
        ):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Sequence cover_frame must be a SequenceCoverFrame or None",
                entity_id=sequence_id,
                path=f"sequences.{sequence_id}.cover_frame",
                details={"cover_frame": repr(cover_frame)},
            )
        object.__setattr__(self, "cover_frame", cover_frame)


class Project:
    """One Sequence, one composite Timeline graph and the shared Asset set."""

    def __init__(
        self,
        *,
        id: EntityId,
        name: str,
        sequence: Sequence,
        timeline: Timeline,
        metadata: Metadata | None = None,
        animation_resources: Sequence[AnimationResource] = (),
        media_bins: Sequence[MediaBin] = (),
    ) -> None:
        project_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Project name must be a string",
                entity_id=project_id,
                details={"name": repr(name)},
            )
        if not isinstance(sequence, Sequence):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Project sequence must be a Sequence",
                entity_id=project_id,
            )
        if not isinstance(timeline, Timeline):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Project timeline must be a Timeline",
                entity_id=project_id,
            )
        self._id = project_id
        self._name = name
        self._assets: tuple[Asset, ...] = ()
        self._sequence = sequence
        self._timeline = timeline
        self._animation_resources: tuple[AnimationResource, ...] = tuple(
            animation_resources
        )
        self._media_bins: tuple[MediaBin, ...] = validate_media_bins(
            tuple(media_bins)
        )
        self._metadata = validate_metadata(metadata)
        self.validate()

    @property
    def id(self) -> EntityId:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)

    @property
    def assets(self) -> tuple[Asset, ...]:
        return self._assets

    @property
    def animation_resources(self) -> tuple[AnimationResource, ...]:
        """The persistent controlled animation resources of this Project."""

        return self._animation_resources

    @property
    def media_bins(self) -> tuple[MediaBin, ...]:
        """The persistent controlled media-bin hierarchy of this Project."""

        return self._media_bins

    @property
    def color_interpretations(self) -> tuple[VideoColorInterpretation, ...]:
        """The persistent input color interpretations of this Project."""

        return self._sequence.color_interpretations

    @property
    def sequence(self) -> Sequence:
        return self._sequence

    @property
    def timeline(self) -> Timeline:
        return self._timeline

    @classmethod
    def create(
        cls,
        *,
        name: str,
        sequence_name: str,
        timeline_name: str,
        program_settings: ProgramSettings,
        project_id: EntityId | None = None,
        sequence_id: EntityId | None = None,
        timeline_id: EntityId | None = None,
        metadata: Metadata | None = None,
        markers: Sequence[SequenceMarker] = (),
    ) -> Project:
        from uuid import uuid4

        resolved_project_id = project_id or f"project-{uuid4().hex}"
        resolved_sequence_id = sequence_id or f"sequence-{uuid4().hex}"
        resolved_timeline_id = timeline_id or f"timeline-{uuid4().hex}"
        return cls(
            id=resolved_project_id,
            name=name,
            sequence=Sequence(
                resolved_sequence_id,
                sequence_name,
                resolved_timeline_id,
                program_settings,
                tuple(markers),
            ),
            timeline=Timeline(resolved_timeline_id, timeline_name),
            metadata=metadata,
        )

    def add_asset(
        self,
        *,
        asset_id: EntityId,
        name: str,
        semantic_media_target: object,
        streams: Sequence[object],
        expected_media_baseline: object | None = None,
        confirmed_stream_ids: Sequence[EntityId] | None = None,
        metadata: Metadata | None = None,
        media_bin_id: EntityId | None = None,
        user_metadata: AssetUserMetadata | None = None,
        validation: MediaValidationRecord | None = None,
    ) -> Asset:
        asset = Asset(
            id=asset_id,
            name=name,
            semantic_media_target=semantic_media_target,
            streams=tuple(streams),
            expected_media_baseline=expected_media_baseline,
            confirmed_stream_ids=confirmed_stream_ids,
            metadata=metadata,
            media_bin_id=media_bin_id,
            user_metadata=user_metadata,
            validation=validation,
        )
        if any(existing.id == asset.id for existing in self._assets):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Asset ID already exists in this Project",
                entity_id=asset.id,
                path=f"assets.{asset.id}",
            )
        if asset.media_bin_id is not None and self.find_media_bin(
            asset.media_bin_id
        ) is None:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Asset media bin was not found in the Project",
                entity_id=asset.media_bin_id,
                path=f"assets.{asset.id}.media_bin_id",
                details={"entity_type": "media_bin"},
            )
        self._replace_assets((*self._assets, asset))
        return asset

    def get_asset(self, asset_id: EntityId) -> Asset:
        requested_id = validate_entity_id(asset_id)
        for asset in self._assets:
            if asset.id == requested_id:
                return asset
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Project Asset was not found",
            entity_id=requested_id,
            path=f"assets.{requested_id}",
            details={"entity_type": "asset"},
        )

    def get_animation_resource(
        self, resource_id: EntityId
    ) -> AnimationResource:
        """Return one persistent animation resource or raise a typed error."""

        requested_id = validate_entity_id(resource_id)
        for resource in self._animation_resources:
            if resource.id == requested_id:
                return resource
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Project animation resource was not found",
            entity_id=requested_id,
            path=f"animation_resources.{requested_id}",
            details={"entity_type": "animation_resource"},
        )

    def add_animation_resource(self, resource: AnimationResource) -> None:
        """Publish one animation resource, rejecting duplicate identity."""

        if not isinstance(resource, AnimationResource):
            raise CoreError(
                ErrorCode.INVALID_ANIMATION,
                "Animation resources must be AnimationResource values",
                path="animation_resources",
                details={"reason": "invalid_animation_resource"},
            )
        if any(
            existing.id == resource.id
            for existing in self._animation_resources
        ):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Animation resource ID already exists in this Project",
                entity_id=resource.id,
                path=f"animation_resources.{resource.id}",
            )
        self._replace_animation_resources(
            (*self._animation_resources, resource)
        )

    def remove_animation_resource(
        self, resource_id: EntityId
    ) -> AnimationResource:
        """Remove one unreferenced animation resource."""

        resource = self.get_animation_resource(resource_id)
        for track in self._timeline.graphics_tracks:
            for item in track.graphics_objects:
                if (
                    isinstance(item, AnimationStickerObject)
                    and item.resource_id == resource.id
                ):
                    raise CoreError(
                        ErrorCode.ENTITY_IN_USE,
                        "Animation resource is referenced by a sticker",
                        entity_id=resource.id,
                        path=f"animation_resources.{resource.id}",
                        details={
                            "track_id": track.id,
                            "object_id": item.id,
                        },
                    )
        self._replace_animation_resources(
            tuple(
                value
                for value in self._animation_resources
                if value.id != resource.id
            )
        )
        return resource

    def _replace_animation_resources(
        self, resources: Sequence[AnimationResource]
    ) -> None:
        previous = self._animation_resources
        self._animation_resources = tuple(resources)
        try:
            self.validate()
        except CoreError:
            self._animation_resources = previous
            raise

    def find_media_bin(self, bin_id: EntityId) -> MediaBin | None:
        """Return the media bin with this identity, or ``None``."""

        requested_id = validate_entity_id(bin_id)
        for value in self._media_bins:
            if value.id == requested_id:
                return value
        return None

    def get_media_bin(self, bin_id: EntityId) -> MediaBin:
        """Return one media bin or raise a typed ``ENTITY_NOT_FOUND``."""

        requested_id = validate_entity_id(bin_id)
        value = self.find_media_bin(requested_id)
        if value is None:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Project media bin was not found",
                entity_id=requested_id,
                path=f"media_bins.{requested_id}",
                details={"entity_type": "media_bin"},
            )
        return value

    def add_media_bin(self, media_bin: MediaBin) -> MediaBin:
        """Append one validated media bin to the controlled hierarchy."""

        if not isinstance(media_bin, MediaBin):
            raise CoreError(
                ErrorCode.INVALID_MEDIA_BIN,
                "add_media_bin requires a MediaBin",
                path="media_bins",
                details={"reason": "media_bins_invalid"},
            )
        if self.find_media_bin(media_bin.id) is not None:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Media bin ID already exists in this Project",
                entity_id=media_bin.id,
                path=f"media_bins.{media_bin.id}",
            )
        self._replace_media_bins((*self._media_bins, media_bin))
        return media_bin

    def rename_media_bin(self, bin_id: EntityId, name: str) -> MediaBin:
        """Rename one media bin; sibling-name and shape rules stay enforced."""

        current = self.get_media_bin(bin_id)
        candidate = MediaBin(current.id, name, current.parent_id)
        if candidate == current:
            return current
        self._replace_media_bins(
            tuple(
                candidate if value.id == current.id else value
                for value in self._media_bins
            )
        )
        return candidate

    def move_media_bin(
        self,
        bin_id: EntityId,
        parent_id: EntityId | None,
    ) -> MediaBin:
        """Re-parent one media bin, rejecting self/descendant targets."""

        current = self.get_media_bin(bin_id)
        resolved_parent: EntityId | None = None
        if parent_id is not None:
            resolved_parent = validate_entity_id(parent_id)
            if resolved_parent == current.id:
                raise CoreError(
                    ErrorCode.INVALID_MEDIA_BIN,
                    "A media bin cannot be moved into itself",
                    entity_id=current.id,
                    path=f"media_bins.{current.id}.parent_id",
                    details={"reason": "media_bin_cycle"},
                )
            self.get_media_bin(resolved_parent)
            subtree = media_bin_subtree_ids(self._media_bins, current.id)
            if resolved_parent in subtree:
                raise CoreError(
                    ErrorCode.INVALID_MEDIA_BIN,
                    "A media bin cannot be moved into its own descendant",
                    entity_id=current.id,
                    path=f"media_bins.{current.id}.parent_id",
                    details={
                        "reason": "media_bin_cycle",
                        "parent_id": resolved_parent,
                    },
                )
        candidate = MediaBin(current.id, current.name, resolved_parent)
        if candidate == current:
            return current
        self._replace_media_bins(
            tuple(
                candidate if value.id == current.id else value
                for value in self._media_bins
            )
        )
        return candidate

    def remove_media_bin(self, bin_id: EntityId) -> MediaBin:
        """Delete one media bin, promoting its children and Assets.

        Nothing is lost silently: the direct child bins are re-parented to the
        removed bin's parent and every Asset directly in the bin moves to that
        same destination (``None`` means unclassified at the root). No disk file,
        Clip, Element or Timeline reference is touched. Both collections are
        replaced in **one** candidate and validated together, so a rejected
        candidate leaves the whole Project untouched.
        """

        removed = self.get_media_bin(bin_id)
        destination = removed.parent_id
        promoted_bins = tuple(
            (
                value
                if value.parent_id != removed.id
                else MediaBin(value.id, value.name, destination)
            )
            for value in self._media_bins
            if value.id != removed.id
        )
        moved_assets = tuple(
            (
                value
                if value.media_bin_id != removed.id
                else Asset(
                    id=value.id,
                    name=value.name,
                    semantic_media_target=value.semantic_media_target,
                    streams=value.streams,
                    expected_media_baseline=value.expected_media_baseline,
                    confirmed_stream_ids=value.confirmed_stream_ids,
                    metadata=value.metadata,
                    media_bin_id=destination,
                    user_metadata=value.user_metadata,
                )
            )
            for value in self._assets
        )
        self._replace_media_bins_and_assets(promoted_bins, moved_assets)
        return removed

    def move_assets_to_bin(
        self,
        asset_ids: Sequence[EntityId],
        bin_id: EntityId | None,
    ) -> tuple[Asset, ...]:
        """Move every requested Asset into one bin (``None`` = unclassified).

        The whole batch is assigned in one candidate and validated once, so an
        unknown Asset or bin identity rejects every move instead of leaving a
        partially organized selection.
        """

        requested_ids = tuple(
            validate_entity_id(value) for value in tuple(asset_ids)
        )
        if not requested_ids:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "move_assets_to_bin requires at least one Asset",
                path="assets",
                details={"reason": "asset_selection_empty"},
            )
        if len(set(requested_ids)) != len(requested_ids):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "move_assets_to_bin requires unique Asset identities",
                path="assets",
                details={"reason": "asset_selection_duplicate"},
            )
        if bin_id is not None:
            self.get_media_bin(bin_id)
        targets: dict[EntityId, Asset] = {}
        for asset_id in requested_ids:
            current = self.get_asset(asset_id)
            targets[asset_id] = current
        if all(value.media_bin_id == bin_id for value in targets.values()):
            return tuple(targets[asset_id] for asset_id in requested_ids)
        moved = tuple(
            (
                Asset(
                    id=value.id,
                    name=value.name,
                    semantic_media_target=value.semantic_media_target,
                    streams=value.streams,
                    expected_media_baseline=value.expected_media_baseline,
                    confirmed_stream_ids=value.confirmed_stream_ids,
                    metadata=value.metadata,
                    media_bin_id=bin_id,
                    user_metadata=value.user_metadata,
                )
                if value.id in targets
                else value
            )
            for value in self._assets
        )
        self._replace_assets(moved)
        return tuple(
            next(value for value in moved if value.id == asset_id)
            for asset_id in requested_ids
        )

    def set_asset_user_metadata(
        self,
        asset_id: EntityId,
        user_metadata: AssetUserMetadata | None,
    ) -> Asset:
        """Replace one Asset's low-risk user overrides.

        ``None`` clears every override, so the panel falls back to the imported
        name and shows no notes/tags. Media facts (target, baseline, Streams,
        confirmed set, binding) are copied verbatim and never derived from user
        text.
        """

        current = self.get_asset(asset_id)
        resolved = (
            AssetUserMetadata() if user_metadata is None else user_metadata
        )
        if not isinstance(resolved, AssetUserMetadata):
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "user_metadata must be an AssetUserMetadata or None",
                entity_id=current.id,
                path=f"assets.{current.id}.user_metadata",
                details={"reason": "asset_user_metadata_invalid"},
            )
        if resolved == current.user_metadata:
            return current
        replacement = Asset(
            id=current.id,
            name=current.name,
            semantic_media_target=current.semantic_media_target,
            streams=current.streams,
            expected_media_baseline=current.expected_media_baseline,
            confirmed_stream_ids=current.confirmed_stream_ids,
            metadata=current.metadata,
            media_bin_id=current.media_bin_id,
            user_metadata=resolved,
        )
        self._replace_asset(asset_id=current.id, replacement=replacement)
        return replacement

    def _replace_media_bins(self, bins: Sequence[MediaBin]) -> None:
        previous = self._media_bins
        self._media_bins = validate_media_bins(tuple(bins))
        try:
            self.validate()
        except CoreError:
            self._media_bins = previous
            raise

    def _replace_media_bins_and_assets(
        self,
        bins: Sequence[MediaBin],
        assets: Sequence[Asset],
    ) -> None:
        """Publish a bin change and its Asset moves as one validated candidate.

        Deleting a non-empty bin changes both collections at once; assigning
        them separately would expose an intermediate state whose Asset
        references an already-removed bin.
        """

        previous_bins = self._media_bins
        previous_assets = self._assets
        self._media_bins = validate_media_bins(tuple(bins))
        self._assets = tuple(assets)
        try:
            self.validate()
        except CoreError:
            self._media_bins = previous_bins
            self._assets = previous_assets
            raise

    def get_color_interpretation(
        self,
        asset_id: EntityId,
        stream_id: EntityId,
    ) -> VideoColorInterpretation | None:
        """Return the interpretation for one video Stream, if one exists."""

        resolved_asset = validate_entity_id(asset_id)
        resolved_stream = validate_entity_id(stream_id)
        for interpretation in self.color_interpretations:
            if (
                interpretation.asset_id == resolved_asset
                and interpretation.stream_id == resolved_stream
            ):
                return interpretation
        return None

    def set_color_interpretation(
        self, interpretation: VideoColorInterpretation
    ) -> None:
        """Publish one interpretation, replacing the same Stream's value.

        The candidate is validated against the current Assets before any state
        changes, so a wrong Asset/Stream pair or a non-video Stream leaves the
        Project untouched.
        """

        if not isinstance(interpretation, VideoColorInterpretation):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "color interpretation must be a VideoColorInterpretation",
                path="color_interpretations",
                details={"reason": "invalid_video_color_interpretation"},
            )
        self._validate_color_target(interpretation)
        previous = self._sequence
        replaced = False
        updated: list[VideoColorInterpretation] = []
        for value in previous.color_interpretations:
            if (
                value.asset_id == interpretation.asset_id
                and value.stream_id == interpretation.stream_id
            ):
                updated.append(interpretation)
                replaced = True
            else:
                updated.append(value)
        if not replaced:
            updated.append(interpretation)
        self._replace_sequence(
            replace(previous, color_interpretations=tuple(updated))
        )

    def remove_color_interpretation(
        self,
        asset_id: EntityId,
        stream_id: EntityId,
    ) -> VideoColorInterpretation:
        """Remove one persistent interpretation and return it."""

        current = self.get_color_interpretation(asset_id, stream_id)
        if current is None:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Video color interpretation was not found",
                entity_id=validate_entity_id(stream_id),
                path=f"color_interpretations.{stream_id}",
                details={"entity_type": "video_color_interpretation"},
            )
        previous = self._sequence
        self._replace_sequence(
            replace(
                previous,
                color_interpretations=tuple(
                    value
                    for value in previous.color_interpretations
                    if value is not current
                ),
            )
        )
        return current

    def set_cover_frame(self, cover_frame: SequenceCoverFrame | None) -> None:
        """Publish or clear the Sequence cover-frame selection.

        The cover is Sequence-owned content: it never adds a Clip, never changes
        the Timeline and never extends the Sequence duration. ``None`` clears
        the selection. A misaligned frame, an out-of-range Program time or an
        unresolvable value leaves the Project untouched because the candidate is
        validated before the Sequence is replaced.
        """

        if cover_frame is not None and not isinstance(
            cover_frame, SequenceCoverFrame
        ):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "cover_frame must be a SequenceCoverFrame or None",
                entity_id=self._sequence.id,
                path=f"sequences.{self._sequence.id}.cover_frame",
                details={"reason": "invalid_sequence_cover_frame"},
            )
        if cover_frame is not None:
            self._validate_cover_frame_time(cover_frame)
        self._replace_sequence(
            replace(self._sequence, cover_frame=cover_frame)
        )

    def _validate_cover_frame_time(self, cover_frame: SequenceCoverFrame) -> None:
        """Reject a newly captured cover time outside the current program.

        A new selection must describe a picture this Sequence can really show, so
        the time has to be an exact edit frame inside the closed Program range
        ``[0, EOS]`` (frame-aligned ``EOS`` is the accepted final frame, not an
        off-by-one). This range check runs when a cover is captured, not on every
        aggregate validation: a later trim may legitimately move the Program end
        in front of an existing poster, and that must be reported as a stale
        selection instead of silently rewriting or rejecting the Project.
        """

        self._validate_cover_frame_alignment(cover_frame)
        eos = self._timeline.duration
        if cover_frame.frame > eos:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Cover frame time is outside the Sequence program range",
                entity_id=self._sequence.id,
                path=f"sequences.{self._sequence.id}.cover_frame.frame",
                details={
                    "reason": "cover_frame_out_of_range",
                    "frame": repr(cover_frame.frame),
                    "eos": repr(eos),
                },
            )

    def _validate_cover_frame_alignment(
        self, cover_frame: SequenceCoverFrame
    ) -> None:
        """Reject a cover time that is not an exact Sequence edit frame."""

        edit_rate = self._sequence.program_settings.edit_rate
        if not edit_rate.is_aligned(cover_frame.frame):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Cover frame time is not aligned to the Sequence edit rate",
                entity_id=self._sequence.id,
                path=f"sequences.{self._sequence.id}.cover_frame.frame",
                details={
                    "reason": "frame_misaligned",
                    "frame": repr(cover_frame.frame),
                },
            )

    def _validate_color_target(
        self, interpretation: VideoColorInterpretation
    ) -> None:
        asset = next(
            (
                value
                for value in self._assets
                if value.id == interpretation.asset_id
            ),
            None,
        )
        if asset is None:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Color interpretation Asset was not found in the Project",
                entity_id=interpretation.asset_id,
                path=f"color_interpretations.{interpretation.stream_id}",
                details={"entity_type": "asset"},
            )
        stream = asset.get_stream(interpretation.stream_id)
        if not isinstance(stream, VideoStream):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Color interpretation must target a video Stream",
                entity_id=interpretation.stream_id,
                path=f"color_interpretations.{interpretation.stream_id}",
                details={"reason": "invalid_video_color_interpretation"},
            )

    def edit_timeline(self, timeline_id: EntityId) -> "TimelineEditor":
        from ._timeline_editor import TimelineEditor

        return TimelineEditor(self, timeline_id)

    def validate(self) -> None:
        """Validate the whole aggregate or raise a typed ``CoreError``."""

        if self._sequence.timeline_id != self._timeline.id:
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Sequence must own the exact Project Timeline graph",
                entity_id=self._sequence.id,
                path="sequence.timeline_id",
                details={
                    "sequence_timeline_id": self._sequence.timeline_id,
                    "timeline_id": self._timeline.id,
                },
            )
        self._timeline.validate_main_media_track_id(
            self._sequence.main_media_track_id
        )
        self._timeline.validate_main_caption_track_id(
            self._sequence.main_caption_track_id
        )
        assets = {asset.id: asset for asset in self._assets}
        if len(assets) != len(self._assets):
            seen: set[EntityId] = set()
            duplicate: EntityId | None = None
            for asset in self._assets:
                if asset.id in seen:
                    duplicate = asset.id
                    break
                seen.add(asset.id)
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Project Asset IDs must be unique",
                entity_id=duplicate,
                path=f"assets.{duplicate}",
            )
        for interpretation in self.color_interpretations:
            self._validate_color_target(interpretation)
        validate_media_bins(self._media_bins)
        bin_ids = {value.id for value in self._media_bins}
        for asset in self._assets:
            if asset.media_bin_id is None:
                continue
            if asset.media_bin_id not in bin_ids:
                raise CoreError(
                    ErrorCode.INVALID_MEDIA_BIN,
                    "An Asset media bin must exist in the Project",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.media_bin_id",
                    details={
                        "reason": "asset_media_bin_missing",
                        "media_bin_id": asset.media_bin_id,
                    },
                )
        resource_ids = {resource.id for resource in self._animation_resources}
        if len(resource_ids) != len(self._animation_resources):
            seen: set[EntityId] = set()
            duplicate: EntityId | None = None
            for resource in self._animation_resources:
                if resource.id in seen:
                    duplicate = resource.id
                    break
                seen.add(resource.id)
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Project animation resource IDs must be unique",
                entity_id=duplicate,
                path=f"animation_resources.{duplicate}",
            )
        for track in self._timeline.graphics_tracks:
            for item in track.graphics_objects:
                if isinstance(item, AnimationStickerObject):
                    validate_animation_resource_references(
                        resources=self._animation_resources,
                        sticker=item,
                    )
        if self._sequence.cover_frame is not None:
            self._validate_cover_frame_alignment(self._sequence.cover_frame)
        edit_rate = self._sequence.program_settings.edit_rate
        for track in self._timeline.caption_tracks:
            validate_caption_cues_against_program(
                track.caption,
                edit_rate=edit_rate,
                track_id=track.id,
            )
        for clip in self._timeline.clips:
            validate_clip_media_bindings(
                clip,
                timeline_id=self._timeline.id,
                edit_rate=edit_rate,
                assets=assets,
            )

    def _clone_for_edit(self) -> "Project":
        """Return an independent aggregate that shares immutable sub-objects.

        The clone is created without re-validation because the aggregate is
        already valid; the editing engine mutates only the Timeline and the
        main Media Track identity and re-validates after every change. This is
        the composite analogue of ``clone_target_project`` and keeps the
        Assets and all value objects immutable.
        """

        clone = object.__new__(Project)
        clone._id = self._id
        clone._name = self._name
        clone._assets = self._assets
        clone._sequence = self._sequence
        clone._timeline = self._timeline
        clone._animation_resources = self._animation_resources
        clone._media_bins = self._media_bins
        clone._metadata = self._metadata
        return clone

    def _replace_assets(self, assets: Sequence[Asset]) -> None:
        previous = self._assets
        self._assets = tuple(assets)
        try:
            self.validate()
        except CoreError:
            self._assets = previous
            raise

    def _replace_timeline(self, timeline: Timeline) -> None:
        previous = self._timeline
        self._timeline = timeline
        try:
            self.validate()
        except CoreError:
            self._timeline = previous
            raise

    def _replace_sequence(self, sequence: Sequence) -> None:
        previous = self._sequence
        self._sequence = sequence
        try:
            self.validate()
        except CoreError:
            self._sequence = previous
            raise

    def _replace_program_settings(self, program_settings: ProgramSettings) -> None:
        self._replace_sequence(
            replace(self._sequence, program_settings=program_settings)
        )

    def _replace_sequence_markers(
        self, markers: Sequence[SequenceMarker]
    ) -> None:
        self._replace_sequence(
            replace(self._sequence, markers=tuple(markers))
        )

    def _replace_main_caption_track(self, track_id: EntityId | None) -> None:
        self._replace_sequence(
            replace(self._sequence, main_caption_track_id=track_id)
        )

    def _replace_timeline_and_main_tracks(
        self,
        timeline: Timeline,
        main_media_track_id: EntityId | None,
        main_caption_track_id: EntityId | None,
    ) -> None:
        """Publish a new graph and both main Track identities atomically."""

        previous_timeline = self._timeline
        previous_sequence = self._sequence
        candidate_sequence = replace(
            previous_sequence,
            main_media_track_id=main_media_track_id,
            main_caption_track_id=main_caption_track_id,
        )
        self._timeline = timeline
        self._sequence = candidate_sequence
        try:
            self.validate()
        except CoreError:
            self._timeline = previous_timeline
            self._sequence = previous_sequence
            raise

    def _replace_timeline_and_main_caption_track(
        self,
        timeline: Timeline,
        track_id: EntityId | None,
    ) -> None:
        """Publish a new graph and main Caption Track identity atomically.

        Removing the main Caption Track must not be observable as two states
        (graph without the Track, then a cleared identity). The candidate
        Sequence is built before any state is touched, so an invalid id cannot
        leave the modified graph behind.
        """

        previous_timeline = self._timeline
        previous_sequence = self._sequence
        candidate_sequence = replace(
            previous_sequence,
            main_caption_track_id=track_id,
        )
        self._timeline = timeline
        self._sequence = candidate_sequence
        try:
            self.validate()
        except CoreError:
            self._timeline = previous_timeline
            self._sequence = previous_sequence
            raise

    def _replace_main_media_track(self, track_id: EntityId | None) -> None:
        self._replace_sequence(
            replace(self._sequence, main_media_track_id=track_id)
        )

    def _replace_timeline_and_main_media_track(
        self,
        timeline: Timeline,
        track_id: EntityId | None,
    ) -> None:
        """Publish a new graph and main Media Track identity as one candidate.

        Removing the main Media Track must not be visible as two intermediate
        states (graph without the Track, then a cleared identity), so both
        changes are assigned together, validated once and rolled back together.
        Validation is never disabled for either half.

        The candidate Sequence is constructed **before** any state is touched:
        a malformed ``track_id`` (for example an empty string) must be rejected
        without leaving the already-modified graph behind.
        """

        previous_timeline = self._timeline
        previous_sequence = self._sequence
        candidate_sequence = replace(
            previous_sequence,
            main_media_track_id=track_id,
        )
        self._timeline = timeline
        self._sequence = candidate_sequence
        try:
            self.validate()
        except CoreError:
            self._timeline = previous_timeline
            self._sequence = previous_sequence
            raise

    def remove_asset(self, asset_id: EntityId) -> Asset:
        """Remove one unreferenced Asset; reject if any Element references it."""

        asset = self.get_asset(asset_id)
        for clip in self._timeline.clips:
            for element in clip.elements:
                if getattr(element, "asset_id", None) == asset.id:
                    raise CoreError(
                        ErrorCode.ENTITY_IN_USE,
                        "Asset is referenced by a Clip Element",
                        entity_id=asset.id,
                        path=f"assets.{asset.id}",
                        details={"clip_id": clip.id, "element_id": element.id},
                    )
        self._assets = tuple(
            value for value in self._assets if value.id != asset.id
        )
        return asset

    def _replace_asset(
        self,
        *,
        asset_id: EntityId,
        replacement: Asset,
    ) -> None:
        """Replace one Asset in place, preserving order and identity."""

        current = self.get_asset(asset_id)
        if replacement.id != current.id:
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Replacement Asset must keep the original Asset ID",
                entity_id=current.id,
                path=f"assets.{current.id}",
                details={"replacement_id": replacement.id},
            )
        previous = self._assets
        self._assets = tuple(
            replacement if value.id == asset_id else value
            for value in self._assets
        )
        try:
            self.validate()
        except CoreError:
            self._assets = previous
            raise

    def to_dict(
        self,
        *,
        target_context: object,
    ) -> dict[str, object]:
        """Encode the Project using the sole v0.9 document format."""
        from ._project_codec import project_to_dict

        return project_to_dict(self, target_context=target_context)

    @classmethod
    def from_dict(
        cls,
        data: object,
        *,
        source_context: object,
    ) -> "Project":
        """Decode a Project document in the sole v0.9 format."""
        from ._project_codec import project_from_dict

        return project_from_dict(data, source_context=source_context)

    def save_json(self, path: str) -> None:
        """Write the sole current Project JSON format using the target path context."""
        import os

        from ._project_codec import project_to_bytes
        from ._media_locator_codec import ProjectDocumentContext
        from ._media_target import MediaPathFlavor

        target = _resolve_path(path)
        flavor = (
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
        )
        context = ProjectDocumentContext(flavor, str(target).replace("\\", "/"))
        target.write_bytes(
            project_to_bytes(self, target_context=context)
        )

    @classmethod
    def load_json(cls, path: str) -> "Project":
        """Read current v0.9 Project JSON using the source path context."""
        import os

        from ._project_codec import project_from_bytes
        from ._media_locator_codec import ProjectDocumentContext
        from ._media_target import MediaPathFlavor

        source = _resolve_path(path)
        flavor = (
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
        )
        context = ProjectDocumentContext(flavor, str(source).replace("\\", "/"))
        return project_from_bytes(
            source.read_bytes(),
            source_context=context,
        )


def _validate_color_interpretations(
    interpretations: tuple[VideoColorInterpretation, ...],
) -> tuple[VideoColorInterpretation, ...]:
    seen: set[tuple[EntityId, EntityId]] = set()
    for interpretation in interpretations:
        if not isinstance(interpretation, VideoColorInterpretation):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "color_interpretations must contain "
                "VideoColorInterpretation values",
                path="color_interpretations",
                details={"reason": "invalid_video_color_interpretation"},
            )
        key = (interpretation.asset_id, interpretation.stream_id)
        if key in seen:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "A video Stream may own at most one color interpretation",
                entity_id=interpretation.stream_id,
                path=f"color_interpretations.{interpretation.stream_id}",
            )
        seen.add(key)
    return interpretations


def _resolve_path(path: str):
    from pathlib import Path

    return Path(path).resolve()
