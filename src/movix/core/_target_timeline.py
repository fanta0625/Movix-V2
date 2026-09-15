from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ._types import EntityId, JSONValue, Metadata
from ._validation import metadata_snapshot, validate_entity_id, validate_metadata
from .editor import _TimelineEditorAlgorithms
from .enums import TrackKind
from .errors import CoreError, ErrorCode
from .models import AVClipLink, MediaClip, TimelineItem, Track
from .time import FrameRate, Time

if TYPE_CHECKING:
    from ._target_project import Project


@dataclass(frozen=True, slots=True, init=False)
class Timeline:
    id: EntityId
    name: str
    tracks: tuple[Track, ...]
    av_clip_links: tuple[AVClipLink, ...]
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        tracks: Sequence[Track] = (),
        metadata: Metadata | None = None,
        *,
        av_clip_links: Sequence[AVClipLink] = (),
    ) -> None:
        timeline_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline name must be a string",
                entity_id=timeline_id,
                details={"name": repr(name)},
            )
        try:
            track_values = tuple(tracks)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline tracks must be a sequence",
                entity_id=timeline_id,
            ) from error

        track_ids: set[EntityId] = set()
        item_ids: set[EntityId] = set()
        item_locations: dict[EntityId, tuple[Track, TimelineItem]] = {}
        for index, track in enumerate(track_values):
            if not isinstance(track, Track):
                raise CoreError(
                    ErrorCode.INVALID_TIMELINE,
                    "Timeline tracks must contain Track values",
                    entity_id=timeline_id,
                    path=f"timelines.{timeline_id}.tracks[{index}]",
                )
            validate_entity_id(track.id)
            if track.id in track_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Track IDs must be unique within a Timeline",
                    entity_id=track.id,
                    path=f"timelines.{timeline_id}.tracks.{track.id}",
                )
            track_ids.add(track.id)
            for item in track.items:
                validate_entity_id(item.id)
                if item.id in item_ids:
                    raise CoreError(
                        ErrorCode.DUPLICATE_ID,
                        "TimelineItem IDs must be unique within a Timeline",
                        entity_id=item.id,
                        path=f"timelines.{timeline_id}.items.{item.id}",
                    )
                item_ids.add(item.id)
                item_locations[item.id] = (track, item)

        try:
            link_values = tuple(av_clip_links)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline av_clip_links must be a sequence",
                entity_id=timeline_id,
            ) from error
        for index, link in enumerate(link_values):
            if not isinstance(link, AVClipLink):
                raise CoreError(
                    ErrorCode.INVALID_TIMELINE,
                    "Timeline av_clip_links must contain AVClipLink values",
                    entity_id=timeline_id,
                    path=f"timelines.{timeline_id}.av_clip_links[{index}]",
                    details={"value_type": type(link).__name__},
                )

        sorted_links = tuple(sorted(link_values, key=lambda link: link.id))
        link_ids: set[EntityId] = set()
        linked_clip_ids: dict[EntityId, EntityId] = {}
        for link in sorted_links:
            if link.id in link_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "AVClipLink IDs must be unique within a Timeline",
                    entity_id=link.id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                )
            link_ids.add(link.id)
            video_location = item_locations.get(link.video_clip_id)
            audio_location = item_locations.get(link.audio_clip_id)
            if video_location is None or audio_location is None:
                missing_clip_id = (
                    link.video_clip_id
                    if video_location is None
                    else link.audio_clip_id
                )
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "AVClipLink member Clip was not found in its Timeline",
                    entity_id=missing_clip_id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                    details={"link_id": link.id, "clip_id": missing_clip_id},
                )
            video_track, video_clip = video_location
            audio_track, audio_clip = audio_location
            if (
                not isinstance(video_clip, MediaClip)
                or video_track.kind != TrackKind.VIDEO
            ):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "AVClipLink video member must be a MediaClip on a video Track",
                    entity_id=link.id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                    details={
                        "video_clip_id": link.video_clip_id,
                        "track_id": video_track.id,
                    },
                )
            if (
                not isinstance(audio_clip, MediaClip)
                or audio_track.kind != TrackKind.AUDIO
            ):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "AVClipLink audio member must be a MediaClip on an audio Track",
                    entity_id=link.id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                    details={
                        "audio_clip_id": link.audio_clip_id,
                        "track_id": audio_track.id,
                    },
                )
            if video_clip.timeline_range != audio_clip.timeline_range:
                raise CoreError(
                    ErrorCode.INVALID_AV_LINK,
                    "AVClipLink members must have identical Timeline ranges",
                    entity_id=link.id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                    details={
                        "video_clip_id": link.video_clip_id,
                        "audio_clip_id": link.audio_clip_id,
                    },
                )
            for clip_id in (link.video_clip_id, link.audio_clip_id):
                previous_link_id = linked_clip_ids.get(clip_id)
                if previous_link_id is not None:
                    raise CoreError(
                        ErrorCode.INVALID_AV_LINK,
                        "A Clip can belong to at most one AVClipLink",
                        entity_id=link.id,
                        path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                        details={
                            "clip_id": clip_id,
                            "conflicting_link_id": previous_link_id,
                        },
                    )
                linked_clip_ids[clip_id] = link.id

        object.__setattr__(self, "id", timeline_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "tracks", track_values)
        object.__setattr__(self, "av_clip_links", sorted_links)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)

    @property
    def duration(self) -> Time:
        duration = Time.zero()
        for track in self.tracks:
            for item in track.items:
                if item.timeline_range.end > duration:
                    duration = item.timeline_range.end
        return duration

    def get_track(self, track_id: EntityId) -> Track:
        requested_id = validate_entity_id(track_id)
        for track in self.tracks:
            if track.id == requested_id:
                return track
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline track was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.tracks.{requested_id}",
            details={"entity_type": "track"},
        )

    def get_item(self, item_id: EntityId) -> TimelineItem:
        requested_id = validate_entity_id(item_id)
        for track in self.tracks:
            for item in track.items:
                if item.id == requested_id:
                    return item
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline item was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.items.{requested_id}",
            details={"entity_type": "timeline_item"},
        )

    def get_av_clip_link(self, link_id: EntityId) -> AVClipLink:
        requested_id = validate_entity_id(link_id)
        for link in self.av_clip_links:
            if link.id == requested_id:
                return link
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline AVClipLink was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.av_clip_links.{requested_id}",
            details={"entity_type": "av_clip_link"},
        )

    def find_av_clip_link_for_clip(
        self, clip_id: EntityId
    ) -> AVClipLink | None:
        requested_id = validate_entity_id(clip_id)
        self.get_item(requested_id)
        for link in self.av_clip_links:
            if requested_id in (link.video_clip_id, link.audio_clip_id):
                return link
        return None


class TimelineEditor(_TimelineEditorAlgorithms):
    def __init__(
        self, project: Project, timeline_id: EntityId
    ) -> None:
        from ._target_project import Project

        if not isinstance(project, Project):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "TimelineEditor requires a target Project",
            )
        resolved_id = validate_entity_id(timeline_id)
        timeline = project.get_timeline(resolved_id)
        if (
            project.sequence.timeline_id != resolved_id
            or timeline.id != resolved_id
        ):
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "TimelineEditor target does not match the Project Sequence graph",
                entity_id=resolved_id,
                path="sequence.timeline_id",
            )
        self._project = project
        self._timeline_id = resolved_id

    @property
    def timeline(self) -> Timeline:
        return self._project.get_timeline(self._timeline_id)

    def _read_edit_rate(self) -> FrameRate:
        return self._project.sequence.program_settings.edit_rate

    def set_main_video_track(self, track_id: EntityId | None) -> None:
        """Set, change or clear the Sequence-owned main video Track identity.

        ``track_id`` must name an existing ``VIDEO`` Track in this Timeline or
        be ``None``. The mutation never moves, removes or reorders Clips or
        Tracks and re-validates the complete Project before publishing.
        """

        self._project._replace_main_video_track(track_id)

    def _build_replacement_timeline(
        self,
        *,
        current: Timeline,
        tracks: tuple[Track, ...],
        av_clip_links: tuple[AVClipLink, ...],
    ) -> Timeline:
        return Timeline(
            id=current.id,
            name=current.name,
            tracks=tracks,
            metadata=current.metadata,
            av_clip_links=av_clip_links,
        )


# Internal foundation imports remain source-compatible during this atomic
# changeset; both names are the same owner and only the public names are
# exported from ``movix.core``.
_TargetTimeline = Timeline
_TargetTimelineEditor = TimelineEditor
