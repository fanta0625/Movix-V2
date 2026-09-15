from __future__ import annotations

from os import name as os_name
from pathlib import Path
from typing import TYPE_CHECKING, Sequence as SequenceCollection
from uuid import uuid4

from ._media_locator_codec import ProjectDocumentContext
from ._sequence_marker import SequenceMarker
from ._sequence_program import ProgramSettings, Sequence
from ._media_target import MediaPathFlavor, SemanticMediaTarget
from ._target_timeline import Timeline, TimelineEditor
from ._types import EntityId, JSONValue, Metadata
from ._validation import metadata_snapshot, validate_entity_id, validate_metadata
from .enums import TrackKind
from .errors import CoreError, ErrorCode
from .models import (
    AVClipLink,
    Asset,
    AssetStream,
    AudioStream,
    MediaClip,
    VideoStream,
)
from .time import TimeRange

if TYPE_CHECKING:
    from ._expected_media_baseline import ExpectedMediaBaseline

class Project:
    def __init__(
        self,
        *,
        id: EntityId,
        name: str,
        sequence: Sequence,
        timeline: Timeline,
        metadata: Metadata | None = None,
    ) -> None:
        project_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Project name must be a string",
                entity_id=project_id,
                details={"name": repr(name)},
            )
        self._id = project_id
        self._name = name
        self._assets: tuple[Asset, ...] = ()
        self._sequence = sequence
        self._timeline = timeline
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

    def to_dict(
        self,
        *,
        target_context: ProjectDocumentContext,
    ) -> dict[str, JSONValue]:
        """Encode the Project using the sole v0.4 document format."""
        from ._project_json_v04 import target_project_to_v04_dict

        return target_project_to_v04_dict(self, target_context=target_context)

    @classmethod
    def from_dict(
        cls,
        data: object,
        *,
        source_context: ProjectDocumentContext,
    ) -> Project:
        """Decode only the sole v0.4 document format."""
        from ._project_json_v04 import target_project_from_v04_dict

        return target_project_from_v04_dict(data, source_context=source_context)

    def save_json(self, path: str | Path) -> None:
        """Write the sole current Project JSON format using the target path context."""
        from ._project_json_v04 import target_project_to_v04_bytes

        target = Path(path).resolve()
        flavor = (
            MediaPathFlavor.WINDOWS if os_name == "nt" else MediaPathFlavor.POSIX
        )
        context = ProjectDocumentContext(flavor, str(target).replace("\\", "/"))
        target.write_bytes(target_project_to_v04_bytes(self, target_context=context))

    @classmethod
    def load_json(cls, path: str | Path) -> Project:
        """Read only current v0.4 Project JSON using the source path context."""
        from ._project_json_v04 import target_project_from_v04_bytes

        source = Path(path).resolve()
        flavor = (
            MediaPathFlavor.WINDOWS if os_name == "nt" else MediaPathFlavor.POSIX
        )
        context = ProjectDocumentContext(flavor, str(source).replace("\\", "/"))
        return target_project_from_v04_bytes(
            source.read_bytes(),
            source_context=context,
        )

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
        markers: SequenceCollection[SequenceMarker] = (),
    ) -> Project:
        resolved_project_id = (
            str(uuid4()) if project_id is None else validate_entity_id(project_id)
        )
        resolved_sequence_id = (
            str(uuid4()) if sequence_id is None else validate_entity_id(sequence_id)
        )
        resolved_timeline_id = (
            str(uuid4()) if timeline_id is None else validate_entity_id(timeline_id)
        )
        timeline = Timeline(
            id=resolved_timeline_id,
            name=timeline_name,
        )
        sequence = Sequence(
            id=resolved_sequence_id,
            name=sequence_name,
            timeline_id=resolved_timeline_id,
            program_settings=program_settings,
            markers=tuple(markers),
        )
        return cls(
            id=resolved_project_id,
            name=name,
            sequence=sequence,
            timeline=timeline,
            metadata=metadata,
        )

    def add_asset(
        self,
        *,
        name: str,
        semantic_media_target: SemanticMediaTarget,
        streams: SequenceCollection[AssetStream],
        expected_media_baseline: ExpectedMediaBaseline | None = None,
        confirmed_stream_ids: SequenceCollection[EntityId] | None = None,
        asset_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Asset:
        resolved_id = (
            str(uuid4()) if asset_id is None else validate_entity_id(asset_id)
        )
        if any(asset.id == resolved_id for asset in self._assets):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Asset ID already exists in Project",
                entity_id=resolved_id,
                path=f"assets.{resolved_id}",
            )
        asset = Asset(
            id=resolved_id,
            name=name,
            semantic_media_target=semantic_media_target,
            streams=streams,
            expected_media_baseline=expected_media_baseline,
            confirmed_stream_ids=confirmed_stream_ids,
            metadata=metadata,
        )
        self._assets = (*self._assets, asset)
        return asset

    def remove_asset(self, asset_id: EntityId) -> Asset:
        asset = self.get_asset(asset_id)
        for track in self._timeline.tracks:
            for item in track.items:
                if isinstance(item, MediaClip) and item.asset_id == asset.id:
                    raise CoreError(
                        ErrorCode.ENTITY_IN_USE,
                        "Asset is referenced by a MediaClip",
                        entity_id=asset.id,
                        path=f"timelines.{self._timeline.id}.items.{item.id}",
                        details={"clip_id": item.id},
                    )
        self._assets = tuple(
            value for value in self._assets if value.id != asset.id
        )
        return asset

    def _replace_asset(
        self,
        *,
        asset_id: EntityId,
        replacement: Asset | None,
    ) -> None:
        """Replace one exact Asset slot while preserving tuple order.

        The editing candidate validates the complete Project after all changes
        in a transaction have been applied, so this seam intentionally permits
        a temporarily incomplete cross-domain candidate.
        """
        requested_id = validate_entity_id(asset_id)
        if replacement is not None:
            if type(replacement) is not Asset:
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Replacement value must be an exact Asset",
                    entity_id=requested_id,
                    path=f"assets.{requested_id}",
                )
            if replacement.id != requested_id:
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Replacement Asset identity does not match the requested slot",
                    entity_id=requested_id,
                    path=f"assets.{requested_id}",
                    details={"replacement_asset_id": replacement.id},
                )

        index = next(
            (
                index
                for index, current in enumerate(self._assets)
                if current.id == requested_id
            ),
            None,
        )
        if index is None:
            if replacement is None:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "Project asset was not found",
                    entity_id=requested_id,
                    path=f"assets.{requested_id}",
                    details={"entity_type": "asset"},
                )
            self._assets = (*self._assets, replacement)
            return

        if replacement is None:
            self._assets = self._assets[:index] + self._assets[index + 1 :]
        else:
            self._assets = (
                *self._assets[:index],
                replacement,
                *self._assets[index + 1 :],
            )

    def _replace_assets(self, assets: SequenceCollection[Asset]) -> None:
        """Replace the complete ordered Asset collection in an edit candidate."""
        try:
            values = tuple(assets)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Project assets must be a sequence",
                path="assets",
            ) from error
        asset_ids: set[EntityId] = set()
        for asset in values:
            if type(asset) is not Asset:
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Project assets must contain exact Asset values",
                    path="assets",
                )
            if asset.id in asset_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Project Asset IDs must be unique",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}",
                )
            asset_ids.add(asset.id)
        self._assets = values

    def get_asset(self, asset_id: EntityId) -> Asset:
        requested_id = validate_entity_id(asset_id)
        for asset in self._assets:
            if asset.id == requested_id:
                return asset
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Project asset was not found",
            entity_id=requested_id,
            path=f"assets.{requested_id}",
            details={"entity_type": "asset"},
        )

    def get_sequence(self, sequence_id: EntityId) -> Sequence:
        requested_id = validate_entity_id(sequence_id)
        if requested_id == self._sequence.id:
            return self._sequence
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Project Sequence was not found",
            entity_id=requested_id,
            path=f"sequences.{requested_id}",
            details={"entity_type": "sequence"},
        )

    def get_timeline(self, timeline_id: EntityId) -> Timeline:
        requested_id = validate_entity_id(timeline_id)
        if requested_id == self._timeline.id:
            return self._timeline
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Project Timeline was not found",
            entity_id=requested_id,
            path=f"timelines.{requested_id}",
            details={"entity_type": "timeline"},
        )

    def edit_timeline(
        self, timeline_id: EntityId
    ) -> TimelineEditor:
        requested_id = validate_entity_id(timeline_id)
        self.get_timeline(requested_id)
        self.validate()
        return TimelineEditor(self, requested_id)

    def validate(self) -> None:
        if not isinstance(self._sequence, Sequence):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Target Project must contain exactly one Sequence",
                path="sequence",
            )
        if not isinstance(self._timeline, Timeline):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Target Project must contain exactly one Timeline graph",
                path="timeline",
            )
        if self._sequence.timeline_id != self._timeline.id:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Sequence must reference the exact Project Timeline graph",
                entity_id=self._sequence.timeline_id,
                path="sequence.timeline_id",
                details={"timeline_id": self._timeline.id},
            )

        asset_ids: set[EntityId] = set()
        for asset in self._assets:
            if not isinstance(asset, Asset):
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Project assets must contain Asset values",
                    details={"value_type": type(asset).__name__},
                )
            if asset.id in asset_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Asset ID is duplicated in Project",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}",
                )
            asset_ids.add(asset.id)
        self._validate_timeline(self._timeline)
        self._validate_main_video_track()

    def _validate_main_video_track(self) -> None:
        main_video_track_id = self._sequence.main_video_track_id
        if main_video_track_id is None:
            return
        track = self._timeline.get_track(main_video_track_id)
        if track.kind is not TrackKind.VIDEO:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Main video Track must be a VIDEO Track",
                entity_id=track.id,
                path=f"sequence.{self._sequence.id}.main_video_track_id",
                details={"kind": track.kind.value},
            )

    def _replace_timeline(self, timeline: Timeline) -> None:
        if not isinstance(timeline, Timeline):
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Replacement value must be a target Timeline",
            )
        if timeline.id != self._timeline.id:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Replacement Timeline identity does not match the Project graph",
                entity_id=timeline.id,
                path=f"timelines.{timeline.id}",
            )
        self._validate_timeline(timeline)
        self._timeline = timeline

    def _replace_program_settings(
        self, program_settings: ProgramSettings
    ) -> None:
        replacement = Sequence(
            id=self._sequence.id,
            name=self._sequence.name,
            timeline_id=self._sequence.timeline_id,
            program_settings=program_settings,
            markers=self._sequence.markers,
            main_video_track_id=self._sequence.main_video_track_id,
        )
        previous = self._sequence
        self._sequence = replacement
        try:
            self._validate_timeline(self._timeline)
        except Exception:
            self._sequence = previous
            raise

    def _replace_sequence_markers(
        self, markers: SequenceCollection[SequenceMarker]
    ) -> None:
        """Atomically replace the Sequence-owned marker collection.

        The replacement candidate is a complete new ``Sequence`` value, so all
        marker identity, uniqueness and frame-alignment rules are validated
        before the published Project changes. On failure the Project is left
        exactly as it was.
        """
        replacement = Sequence(
            id=self._sequence.id,
            name=self._sequence.name,
            timeline_id=self._sequence.timeline_id,
            program_settings=self._sequence.program_settings,
            markers=tuple(markers),
            main_video_track_id=self._sequence.main_video_track_id,
        )
        self._sequence = replacement

    def _replace_main_video_track(
        self, main_video_track_id: EntityId | None
    ) -> None:
        """Atomically replace the Sequence-owned main video Track identity.

        The replacement candidate is a complete new ``Sequence`` value. A
        non-``None`` identity must name an existing ``VIDEO`` Track in the
        owned Timeline; otherwise the published Project is left exactly as it
        was and a typed ``CoreError`` is raised.
        """

        if main_video_track_id is not None:
            track = self._timeline.get_track(main_video_track_id)
            if track.kind is not TrackKind.VIDEO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Main video Track must be a VIDEO Track",
                    entity_id=track.id,
                    path=f"sequence.{self._sequence.id}.main_video_track_id",
                    details={"kind": track.kind.value},
                )
        replacement = Sequence(
            id=self._sequence.id,
            name=self._sequence.name,
            timeline_id=self._sequence.timeline_id,
            program_settings=self._sequence.program_settings,
            markers=self._sequence.markers,
            main_video_track_id=main_video_track_id,
        )
        self._sequence = replacement

    def _validate_timeline(self, timeline: Timeline) -> None:
        editor = TimelineEditor(self, timeline.id)
        for track in timeline.tracks:
            for item in track.items:
                if not isinstance(item, MediaClip):
                    editor._validate_existing_text_clip(track, item)
                    continue
                asset = self.get_asset(item.asset_id)
                stream = asset.get_stream(item.stream_id)
                if isinstance(stream, VideoStream):
                    expected_track_kind = TrackKind.VIDEO
                else:
                    expected_track_kind = TrackKind.AUDIO
                if track.kind != expected_track_kind:
                    raise CoreError(
                        ErrorCode.TRACK_TYPE_MISMATCH,
                        "MediaClip Track kind does not match its AssetStream",
                        entity_id=item.id,
                        path=(
                            f"timelines.{timeline.id}.tracks.{track.id}."
                            f"items.{item.id}"
                        ),
                        details={
                            "track_id": track.id,
                            "track_kind": track.kind.value,
                            "stream_kind": stream.kind.value,
                        },
                    )
                editor._validate_media_clip(track, stream, item)

        for link in timeline.av_clip_links:
            self._validate_av_clip_link(timeline, link)

    def _validate_av_clip_link(
        self, timeline: Timeline, link: AVClipLink
    ) -> None:
        video_clip = timeline.get_item(link.video_clip_id)
        audio_clip = timeline.get_item(link.audio_clip_id)
        if not isinstance(video_clip, MediaClip) or not isinstance(
            audio_clip, MediaClip
        ):
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "AVClipLink members must both be MediaClips",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
            )
        if video_clip.asset_id != audio_clip.asset_id:
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "AVClipLink members must reference the same Asset",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
            )
        asset = self.get_asset(video_clip.asset_id)
        video_stream = asset.get_stream(video_clip.stream_id)
        audio_stream = asset.get_stream(audio_clip.stream_id)
        if not isinstance(video_stream, VideoStream) or not isinstance(
            audio_stream, AudioStream
        ):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "AVClipLink members must reference video and audio streams",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
            )
        video_asset_range = TimeRange(
            start=(
                video_stream.presentation_offset + video_clip.source_range.start
            ),
            duration=video_clip.source_range.duration,
        )
        audio_asset_range = TimeRange(
            start=(
                audio_stream.presentation_offset + audio_clip.source_range.start
            ),
            duration=audio_clip.source_range.duration,
        )
        if video_asset_range != audio_asset_range:
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "AVClipLink members must map to the same Asset presentation range",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                details={
                    "video_clip_id": video_clip.id,
                    "audio_clip_id": audio_clip.id,
                    "video_asset_range": repr(video_asset_range),
                    "audio_asset_range": repr(audio_asset_range),
                },
            )


# Internal foundation imports remain source-compatible during this atomic
# changeset; this is one class identity, not a second Project route.
_TargetProject = Project
