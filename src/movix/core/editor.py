from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import uuid4

from ._types import EntityId, Metadata
from ._validation import validate_entity_id
from .enums import ConformPolicy, TrackKind
from .errors import CoreError, ErrorCode
from .models import (
    AVClipLink,
    AudioStream,
    MediaClip,
    TextClip,
    Timeline,
    TimelineItem,
    Track,
    VideoStream,
)
from .time import Time, TimeRange

if TYPE_CHECKING:
    from .models import Project


@dataclass(frozen=True, slots=True)
class SplitResult:
    left: TimelineItem
    right: TimelineItem


@dataclass(frozen=True, slots=True)
class LinkedAVClips:
    link: AVClipLink
    video: MediaClip
    audio: MediaClip


class TimelineEditor:
    def __init__(self, project: Project, timeline_id: EntityId) -> None:
        from .models import Project

        if not isinstance(project, Project):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "TimelineEditor requires a Project",
            )
        resolved_id = validate_entity_id(timeline_id)
        project.get_timeline(resolved_id)
        self._project = project
        self._timeline_id = resolved_id

    @property
    def timeline(self) -> Timeline:
        return self._project.get_timeline(self._timeline_id)

    def add_track(
        self,
        *,
        name: str,
        kind: TrackKind,
        index: int | None = None,
        track_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Track:
        timeline = self.timeline
        if index is None:
            target_index = len(timeline.tracks)
        elif (
            isinstance(index, bool)
            or not isinstance(index, int)
            or index < 0
            or index > len(timeline.tracks)
        ):
            raise CoreError(
                ErrorCode.INVALID_TRACK_ORDER,
                "Track insertion index is outside the valid range",
                entity_id=timeline.id,
                details={"index": repr(index), "track_count": len(timeline.tracks)},
            )
        else:
            target_index = index

        resolved_id = str(uuid4()) if track_id is None else validate_entity_id(track_id)
        if any(track.id == resolved_id for track in timeline.tracks):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Track ID already exists in Timeline",
                entity_id=resolved_id,
                path=f"timelines.{timeline.id}.tracks.{resolved_id}",
            )
        track = Track(
            id=resolved_id,
            name=name,
            kind=kind,
            items=(),
            metadata=metadata,
        )
        tracks = list(timeline.tracks)
        tracks.insert(target_index, track)
        self._commit_tracks(tracks)
        return track

    def remove_track(self, track_id: EntityId) -> Track:
        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.items:
            raise CoreError(
                ErrorCode.ENTITY_IN_USE,
                "Non-empty Track cannot be removed",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"item_count": len(track.items)},
            )
        self._commit_tracks(
            value for value in timeline.tracks if value.id != track.id
        )
        return track

    def reorder_track(self, track_id: EntityId, new_index: int) -> Track:
        timeline = self.timeline
        track = timeline.get_track(track_id)
        if (
            isinstance(new_index, bool)
            or not isinstance(new_index, int)
            or new_index < 0
            or new_index >= len(timeline.tracks)
        ):
            raise CoreError(
                ErrorCode.INVALID_TRACK_ORDER,
                "Track index is outside the valid range",
                entity_id=track.id,
                details={
                    "new_index": repr(new_index),
                    "track_count": len(timeline.tracks),
                },
            )
        tracks = list(timeline.tracks)
        old_index = next(
            index for index, value in enumerate(tracks) if value.id == track.id
        )
        tracks.pop(old_index)
        tracks.insert(new_index, track)
        self._commit_tracks(tracks)
        return track

    def insert_media_clip(
        self,
        *,
        track_id: EntityId,
        asset_id: EntityId,
        stream_id: EntityId,
        at: Time,
        source_range: TimeRange,
        name: str = "",
        conform: ConformPolicy = ConformPolicy.NONE,
        clip_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> MediaClip:
        timeline = self.timeline
        track = timeline.get_track(track_id)
        asset = self._project.get_asset(asset_id)
        stream = asset.get_stream(stream_id)
        if not isinstance(at, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "MediaClip at must be a Time",
                details={"at": repr(at)},
            )
        if not isinstance(source_range, TimeRange):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "MediaClip source_range must be a TimeRange",
                details={"source_range": repr(source_range)},
            )

        resolved_id = str(uuid4()) if clip_id is None else validate_entity_id(clip_id)
        self._ensure_item_id_available(resolved_id)
        clip = MediaClip(
            id=resolved_id,
            name=name,
            asset_id=asset.id,
            stream_id=stream.id,
            source_range=source_range,
            timeline_range=TimeRange(start=at, duration=source_range.duration),
            conform=conform,
            metadata=metadata,
        )
        self._validate_media_clip(track, stream, clip)
        self._commit_item(track, clip)
        return clip

    def link_av_clips(
        self,
        *,
        video_clip_id: EntityId,
        audio_clip_id: EntityId,
        link_id: EntityId | None = None,
    ) -> AVClipLink:
        timeline = self.timeline
        resolved_video_clip_id = validate_entity_id(video_clip_id)
        resolved_audio_clip_id = validate_entity_id(audio_clip_id)
        timeline.get_item(resolved_video_clip_id)
        timeline.get_item(resolved_audio_clip_id)
        resolved_link_id = (
            self._new_av_link_id()
            if link_id is None
            else validate_entity_id(link_id)
        )
        self._ensure_av_link_id_available(resolved_link_id)
        link = AVClipLink(
            id=resolved_link_id,
            video_clip_id=resolved_video_clip_id,
            audio_clip_id=resolved_audio_clip_id,
        )
        self._commit_av_clip_links((*timeline.av_clip_links, link))
        return link

    def insert_linked_av_clips(
        self,
        *,
        video_track_id: EntityId,
        audio_track_id: EntityId,
        asset_id: EntityId,
        video_stream_id: EntityId,
        audio_stream_id: EntityId,
        at: Time,
        asset_source_range: TimeRange,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_conform: ConformPolicy = ConformPolicy.NONE,
        video_name: str = "",
        audio_name: str = "",
        video_metadata: Metadata | None = None,
        audio_metadata: Metadata | None = None,
    ) -> LinkedAVClips:
        timeline = self.timeline
        video_track = timeline.get_track(video_track_id)
        audio_track = timeline.get_track(audio_track_id)
        asset = self._project.get_asset(asset_id)
        video_stream = asset.get_stream(video_stream_id)
        audio_stream = asset.get_stream(audio_stream_id)
        if not isinstance(video_stream, VideoStream) or not isinstance(
            audio_stream, AudioStream
        ):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Linked A/V insertion requires video and audio AssetStreams",
                entity_id=asset.id,
                details={
                    "video_stream_id": video_stream.id,
                    "audio_stream_id": audio_stream.id,
                },
            )
        if not isinstance(at, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Linked A/V insertion position must be a Time",
                details={"at": repr(at)},
            )
        if not isinstance(asset_source_range, TimeRange):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "asset_source_range must be a TimeRange",
                details={"asset_source_range": repr(asset_source_range)},
            )
        if asset_source_range.start < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "asset_source_range start must not be negative",
                path="asset_source_range",
                details={"start": repr(asset_source_range.start)},
            )

        video_id = (
            self._new_item_id()
            if video_clip_id is None
            else validate_entity_id(video_clip_id)
        )
        self._ensure_item_id_available(video_id)
        audio_id = (
            self._new_item_id(excluded={video_id})
            if audio_clip_id is None
            else validate_entity_id(audio_clip_id)
        )
        self._ensure_item_id_available(audio_id)
        if video_id == audio_id:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Linked video and audio Clip IDs must be distinct",
                entity_id=video_id,
                path=f"timelines.{timeline.id}.items.{video_id}",
            )
        resolved_link_id = (
            self._new_av_link_id()
            if link_id is None
            else validate_entity_id(link_id)
        )
        self._ensure_av_link_id_available(resolved_link_id)

        video_source_range = self._local_source_range(
            video_stream,
            asset_source_range,
            clip_id=video_id,
        )
        audio_source_range = self._local_source_range(
            audio_stream,
            asset_source_range,
            clip_id=audio_id,
        )
        timeline_range = TimeRange(
            start=at,
            duration=asset_source_range.duration,
        )
        video_clip = MediaClip(
            id=video_id,
            name=video_name,
            asset_id=asset.id,
            stream_id=video_stream.id,
            source_range=video_source_range,
            timeline_range=timeline_range,
            conform=video_conform,
            metadata=video_metadata,
        )
        audio_clip = MediaClip(
            id=audio_id,
            name=audio_name,
            asset_id=asset.id,
            stream_id=audio_stream.id,
            source_range=audio_source_range,
            timeline_range=timeline_range,
            conform=ConformPolicy.NONE,
            metadata=audio_metadata,
        )
        self._validate_media_clip(video_track, video_stream, video_clip)
        self._validate_media_clip(audio_track, audio_stream, audio_clip)

        updated_video_track = self._copy_track(
            video_track,
            items=(*video_track.items, video_clip),
        )
        updated_audio_track = self._copy_track(
            audio_track,
            items=(*audio_track.items, audio_clip),
        )
        link = AVClipLink(
            id=resolved_link_id,
            video_clip_id=video_clip.id,
            audio_clip_id=audio_clip.id,
        )
        track_updates = {
            updated_video_track.id: updated_video_track,
            updated_audio_track.id: updated_audio_track,
        }
        self._commit_timeline(
            tracks=tuple(
                track_updates.get(track.id, track)
                for track in timeline.tracks
            ),
            av_clip_links=(*timeline.av_clip_links, link),
        )
        return LinkedAVClips(link=link, video=video_clip, audio=audio_clip)

    def insert_text_clip(
        self,
        *,
        track_id: EntityId,
        text: str,
        timeline_range: TimeRange,
        name: str = "",
        clip_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> TextClip:
        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.kind != TrackKind.SUBTITLE:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "TextClip requires a subtitle Track",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
            )
        resolved_id = str(uuid4()) if clip_id is None else validate_entity_id(clip_id)
        self._ensure_item_id_available(resolved_id)
        clip = TextClip(
            id=resolved_id,
            name=name,
            text=text,
            timeline_range=timeline_range,
            metadata=metadata,
        )
        self._commit_item(track, clip)
        return clip

    def delete_clip(self, clip_id: EntityId) -> TimelineItem:
        _, track, item = self._locate_item(clip_id)
        self._ensure_item_not_linked(item.id)
        updated_track = self._copy_track(
            track,
            items=(value for value in track.items if value.id != item.id),
        )
        self._commit_track_updates({track.id: updated_track})
        return item

    def move(
        self,
        clip_id: EntityId,
        *,
        new_start: Time,
        target_track_id: EntityId | None = None,
    ) -> TimelineItem:
        if not isinstance(new_start, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Clip new_start must be a Time",
                details={"new_start": repr(new_start)},
            )
        timeline, source_track, item = self._locate_item(clip_id)
        self._ensure_item_not_linked(item.id)
        target_track = (
            source_track
            if target_track_id is None
            else timeline.get_track(target_track_id)
        )
        moved = self._copy_item(
            item,
            timeline_range=TimeRange(
                start=new_start,
                duration=item.timeline_range.duration,
            ),
        )
        if isinstance(moved, MediaClip):
            self._validate_existing_media_clip(target_track, moved)

        if source_track.id == target_track.id:
            updated = self._copy_track(
                source_track,
                items=(
                    moved if value.id == item.id else value
                    for value in source_track.items
                ),
            )
            self._commit_track_updates({source_track.id: updated})
        else:
            updated_source = self._copy_track(
                source_track,
                items=(
                    value for value in source_track.items if value.id != item.id
                ),
            )
            updated_target = self._copy_track(
                target_track,
                items=(*target_track.items, moved),
            )
            self._commit_track_updates(
                {
                    source_track.id: updated_source,
                    target_track.id: updated_target,
                }
            )
        return moved

    def trim_start(self, clip_id: EntityId, new_start: Time) -> TimelineItem:
        if not isinstance(new_start, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Clip new_start must be a Time",
                details={"new_start": repr(new_start)},
            )
        _, track, item = self._locate_item(clip_id)
        self._ensure_item_not_linked(item.id)
        if new_start >= item.timeline_range.end:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "trim_start must remain before the Clip end",
                entity_id=item.id,
            )

        delta = new_start - item.timeline_range.start
        duration = item.timeline_range.duration - delta
        if isinstance(item, MediaClip):
            trimmed = self._copy_item(
                item,
                source_range=TimeRange(
                    start=item.source_range.start + delta,
                    duration=duration,
                ),
                timeline_range=TimeRange(start=new_start, duration=duration),
            )
            self._validate_existing_media_clip(track, trimmed)
        else:
            trimmed = self._copy_item(
                item,
                timeline_range=TimeRange(start=new_start, duration=duration),
            )
            self._validate_existing_text_clip(track, trimmed)
        self._replace_item(track, item.id, (trimmed,))
        return trimmed

    def trim_end(self, clip_id: EntityId, new_end: Time) -> TimelineItem:
        if not isinstance(new_end, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Clip new_end must be a Time",
                details={"new_end": repr(new_end)},
            )
        _, track, item = self._locate_item(clip_id)
        self._ensure_item_not_linked(item.id)
        if new_end <= item.timeline_range.start:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "trim_end must remain after the Clip start",
                entity_id=item.id,
            )

        duration = new_end - item.timeline_range.start
        if isinstance(item, MediaClip):
            trimmed = self._copy_item(
                item,
                source_range=TimeRange(
                    start=item.source_range.start,
                    duration=duration,
                ),
                timeline_range=TimeRange(
                    start=item.timeline_range.start,
                    duration=duration,
                ),
            )
            self._validate_existing_media_clip(track, trimmed)
        else:
            trimmed = self._copy_item(
                item,
                timeline_range=TimeRange(
                    start=item.timeline_range.start,
                    duration=duration,
                ),
            )
            self._validate_existing_text_clip(track, trimmed)
        self._replace_item(track, item.id, (trimmed,))
        return trimmed

    def split(
        self,
        clip_id: EntityId,
        at: Time,
        *,
        right_clip_id: EntityId | None = None,
    ) -> SplitResult:
        if not isinstance(at, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Clip split position must be a Time",
                details={"at": repr(at)},
            )
        _, track, item = self._locate_item(clip_id)
        self._ensure_item_not_linked(item.id)
        if not item.timeline_range.contains_strict(at):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Split position must be strictly inside the Clip",
                entity_id=item.id,
                details={"at": repr(at)},
            )

        offset = at - item.timeline_range.start
        right_duration = item.timeline_range.duration - offset
        right_id = (
            self._new_item_id()
            if right_clip_id is None
            else validate_entity_id(right_clip_id)
        )
        self._ensure_item_id_available(right_id)
        if isinstance(item, MediaClip):
            left = self._copy_item(
                item,
                source_range=TimeRange(
                    start=item.source_range.start,
                    duration=offset,
                ),
                timeline_range=TimeRange(
                    start=item.timeline_range.start,
                    duration=offset,
                ),
            )
            right = self._copy_item(
                item,
                id=right_id,
                source_range=TimeRange(
                    start=item.source_range.start + offset,
                    duration=right_duration,
                ),
                timeline_range=TimeRange(start=at, duration=right_duration),
            )
            self._validate_existing_media_clip(track, left)
            self._validate_existing_media_clip(track, right)
        else:
            left = self._copy_item(
                item,
                timeline_range=TimeRange(
                    start=item.timeline_range.start,
                    duration=offset,
                ),
            )
            right = self._copy_item(
                item,
                id=right_id,
                timeline_range=TimeRange(start=at, duration=right_duration),
            )

        self._replace_item(track, item.id, (left, right))
        return SplitResult(left=left, right=right)

    def merge_split(
        self,
        left_clip_id: EntityId,
        right_clip_id: EntityId,
    ) -> TimelineItem:
        left_id = validate_entity_id(left_clip_id)
        right_id = validate_entity_id(right_clip_id)
        if left_id == right_id:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "merge_split requires two distinct Clips",
                entity_id=left_id,
            )

        _, left_track, left = self._locate_item(left_id)
        _, right_track, right = self._locate_item(right_id)
        self._ensure_item_not_linked(left.id)
        self._ensure_item_not_linked(right.id)
        self._ensure_split_compatible(left_track, left, right_track, right)

        merged_timeline_range = TimeRange(
            start=left.timeline_range.start,
            duration=left.timeline_range.duration + right.timeline_range.duration,
        )
        if isinstance(left, MediaClip) and isinstance(right, MediaClip):
            merged = self._copy_item(
                left,
                source_range=TimeRange(
                    start=left.source_range.start,
                    duration=left.source_range.duration + right.source_range.duration,
                ),
                timeline_range=merged_timeline_range,
            )
            self._validate_existing_media_clip(left_track, merged)
        elif isinstance(left, TextClip) and isinstance(right, TextClip):
            merged = self._copy_item(left, timeline_range=merged_timeline_range)
            self._validate_existing_text_clip(left_track, merged)
        else:
            raise AssertionError("split-compatible Clips must have the same type")

        updated_track = self._copy_track(
            left_track,
            items=(
                merged if value.id == left.id else value
                for value in left_track.items
                if value.id != right.id
            ),
        )
        self._commit_track_updates({left_track.id: updated_track})
        return merged

    def _commit_tracks(self, tracks: Iterable[Track]) -> Timeline:
        current = self.timeline
        return self._commit_timeline(
            tracks=tuple(tracks),
            av_clip_links=current.av_clip_links,
        )

    def _commit_av_clip_links(
        self, av_clip_links: Iterable[AVClipLink]
    ) -> Timeline:
        current = self.timeline
        return self._commit_timeline(
            tracks=current.tracks,
            av_clip_links=tuple(av_clip_links),
        )

    def _commit_timeline(
        self,
        *,
        tracks: tuple[Track, ...],
        av_clip_links: tuple[AVClipLink, ...],
    ) -> Timeline:
        current = self.timeline
        updated = Timeline(
            id=current.id,
            name=current.name,
            edit_rate=current.edit_rate,
            tracks=tracks,
            metadata=current.metadata,
            av_clip_links=av_clip_links,
        )
        self._project._replace_timeline(updated)
        return updated

    def _commit_item(self, track: Track, item: TimelineItem) -> Timeline:
        timeline = self.timeline
        updated_track = Track(
            id=track.id,
            name=track.name,
            kind=track.kind,
            items=(*track.items, item),
            metadata=track.metadata,
        )
        tracks = tuple(
            updated_track if value.id == track.id else value
            for value in timeline.tracks
        )
        return self._commit_tracks(tracks)

    def _ensure_item_id_available(self, item_id: EntityId) -> None:
        timeline = self.timeline
        if any(
            item.id == item_id
            for track in timeline.tracks
            for item in track.items
        ):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "TimelineItem ID already exists in Timeline",
                entity_id=item_id,
                path=f"timelines.{timeline.id}.items.{item_id}",
            )

    def _ensure_av_link_id_available(self, link_id: EntityId) -> None:
        timeline = self.timeline
        if any(link.id == link_id for link in timeline.av_clip_links):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "AVClipLink ID already exists in Timeline",
                entity_id=link_id,
                path=f"timelines.{timeline.id}.av_clip_links.{link_id}",
            )

    def _ensure_item_not_linked(self, item_id: EntityId) -> None:
        link = self.timeline.find_av_clip_link_for_clip(item_id)
        if link is not None:
            raise CoreError(
                ErrorCode.LINKED_EDIT_REQUIRED,
                "Linked Clip must be modified through a linked A/V operation",
                entity_id=item_id,
                path=f"timelines.{self.timeline.id}.av_clip_links.{link.id}",
                details={"link_id": link.id, "clip_id": item_id},
            )

    def _local_source_range(
        self,
        stream: VideoStream | AudioStream,
        asset_source_range: TimeRange,
        *,
        clip_id: EntityId,
    ) -> TimeRange:
        local_start = asset_source_range.start - stream.presentation_offset
        if local_start < Time.zero():
            raise CoreError(
                ErrorCode.SOURCE_OUT_OF_BOUNDS,
                "Asset presentation range starts before the Stream is available",
                entity_id=clip_id,
                path="asset_source_range",
                details={
                    "stream_id": stream.id,
                    "presentation_offset": repr(stream.presentation_offset),
                },
            )
        local_range = TimeRange(
            start=local_start,
            duration=asset_source_range.duration,
        )
        if stream.duration is not None and local_range.end > stream.duration:
            raise CoreError(
                ErrorCode.SOURCE_OUT_OF_BOUNDS,
                "Asset presentation range exceeds the Stream duration",
                entity_id=clip_id,
                path="asset_source_range",
                details={
                    "stream_id": stream.id,
                    "stream_duration": repr(stream.duration),
                },
            )
        return local_range

    def _validate_media_clip(
        self,
        track: Track,
        stream: VideoStream | AudioStream,
        clip: MediaClip,
    ) -> None:
        timeline = self.timeline
        if isinstance(stream, VideoStream):
            if track.kind != TrackKind.VIDEO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Video stream requires a video Track",
                    entity_id=clip.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                )
            if not timeline.edit_rate.is_aligned(
                clip.timeline_range.start
            ) or not timeline.edit_rate.is_aligned(clip.timeline_range.end):
                raise CoreError(
                    ErrorCode.FRAME_MISALIGNED,
                    "Video Clip timeline boundaries must align to edit_rate",
                    entity_id=clip.id,
                    path="timeline_range",
                )
            if stream.frame_rate is None:
                if clip.conform != ConformPolicy.NONE:
                    raise CoreError(
                        ErrorCode.UNSUPPORTED_CONFORM,
                        "nearest_frame requires a known source frame_rate",
                        entity_id=clip.id,
                    )
            elif clip.conform == ConformPolicy.NONE:
                if not stream.frame_rate.is_compatible_with(timeline.edit_rate):
                    raise CoreError(
                        ErrorCode.CONFORM_REQUIRED,
                        "Incompatible source and Timeline frame rates require conform",
                        entity_id=clip.id,
                        details={
                            "source_rate": repr(stream.frame_rate),
                            "edit_rate": repr(timeline.edit_rate),
                        },
                    )
                if not stream.frame_rate.is_aligned(
                    clip.source_range.start
                ) or not stream.frame_rate.is_aligned(clip.source_range.end):
                    raise CoreError(
                        ErrorCode.FRAME_MISALIGNED,
                        "Video Clip source boundaries must align to source frames",
                        entity_id=clip.id,
                        path="source_range",
                    )
        else:
            if track.kind != TrackKind.AUDIO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Audio stream requires an audio Track",
                    entity_id=clip.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                )
            if clip.conform != ConformPolicy.NONE:
                raise CoreError(
                    ErrorCode.UNSUPPORTED_CONFORM,
                    "Audio MediaClip does not support conform",
                    entity_id=clip.id,
                )
        if stream.duration is not None and clip.source_range.end > stream.duration:
            raise CoreError(
                ErrorCode.SOURCE_OUT_OF_BOUNDS,
                "MediaClip source_range exceeds the source stream duration",
                entity_id=clip.id,
                path="source_range",
                details={"stream_duration": repr(stream.duration)},
            )

    def _locate_item(
        self, item_id: EntityId
    ) -> tuple[Timeline, Track, TimelineItem]:
        resolved_id = validate_entity_id(item_id)
        timeline = self.timeline
        for track in timeline.tracks:
            for item in track.items:
                if item.id == resolved_id:
                    return timeline, track, item
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline item was not found",
            entity_id=resolved_id,
            path=f"timelines.{timeline.id}.items.{resolved_id}",
            details={"entity_type": "timeline_item"},
        )

    def _copy_item(
        self,
        item: TimelineItem,
        *,
        id: EntityId | None = None,
        source_range: TimeRange | None = None,
        timeline_range: TimeRange | None = None,
    ) -> TimelineItem:
        resolved_id = item.id if id is None else id
        resolved_timeline_range = (
            item.timeline_range if timeline_range is None else timeline_range
        )
        if isinstance(item, MediaClip):
            return MediaClip(
                id=resolved_id,
                name=item.name,
                asset_id=item.asset_id,
                stream_id=item.stream_id,
                source_range=(
                    item.source_range if source_range is None else source_range
                ),
                timeline_range=resolved_timeline_range,
                conform=item.conform,
                metadata=item.metadata,
            )
        return TextClip(
            id=resolved_id,
            name=item.name,
            text=item.text,
            timeline_range=resolved_timeline_range,
            metadata=item.metadata,
        )

    def _copy_track(
        self, track: Track, *, items: Iterable[TimelineItem]
    ) -> Track:
        return Track(
            id=track.id,
            name=track.name,
            kind=track.kind,
            items=tuple(items),
            metadata=track.metadata,
        )

    def _commit_track_updates(self, updates: dict[EntityId, Track]) -> Timeline:
        return self._commit_tracks(
            updates.get(track.id, track) for track in self.timeline.tracks
        )

    def _replace_item(
        self,
        track: Track,
        item_id: EntityId,
        replacements: tuple[TimelineItem, ...],
    ) -> Timeline:
        items: list[TimelineItem] = []
        for item in track.items:
            if item.id == item_id:
                items.extend(replacements)
            else:
                items.append(item)
        updated_track = self._copy_track(track, items=items)
        return self._commit_track_updates({track.id: updated_track})

    def _validate_existing_media_clip(
        self, track: Track, clip: MediaClip
    ) -> None:
        asset = self._project.get_asset(clip.asset_id)
        stream = asset.get_stream(clip.stream_id)
        self._validate_media_clip(track, stream, clip)

    def _validate_existing_text_clip(self, track: Track, clip: TextClip) -> None:
        timeline = self.timeline
        if track.kind != TrackKind.SUBTITLE:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "TextClip requires a subtitle Track",
                entity_id=clip.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
            )
        if not timeline.edit_rate.is_aligned(
            clip.timeline_range.start
        ) or not timeline.edit_rate.is_aligned(clip.timeline_range.end):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Text Clip timeline boundaries must align to edit_rate",
                entity_id=clip.id,
                path="timeline_range",
            )

    def _ensure_split_compatible(
        self,
        left_track: Track,
        left: TimelineItem,
        right_track: Track,
        right: TimelineItem,
    ) -> None:
        if left_track.id != right_track.id:
            self._raise_split_incompatible(
                left,
                right,
                "merge_split requires Clips on the same Track",
            )
        if type(left) is not type(right):
            self._raise_split_incompatible(
                left,
                right,
                "merge_split requires Clips of the same type",
            )
        if left.timeline_range.end != right.timeline_range.start:
            self._raise_split_incompatible(
                left,
                right,
                "merge_split requires consecutive Timeline ranges",
            )
        if isinstance(left, MediaClip) and isinstance(right, MediaClip):
            if (
                left.name != right.name
                or left.asset_id != right.asset_id
                or left.stream_id != right.stream_id
                or left.conform != right.conform
                or left.metadata != right.metadata
            ):
                self._raise_split_incompatible(
                    left,
                    right,
                    "merge_split requires compatible MediaClip fields",
                )
            if left.source_range.end != right.source_range.start:
                self._raise_split_incompatible(
                    left,
                    right,
                    "merge_split requires consecutive MediaClip source ranges",
                )
        elif isinstance(left, TextClip) and isinstance(right, TextClip):
            if (
                left.name != right.name
                or left.text != right.text
                or left.metadata != right.metadata
            ):
                self._raise_split_incompatible(
                    left,
                    right,
                    "merge_split requires compatible TextClip fields",
                )

    def _raise_split_incompatible(
        self,
        left: TimelineItem,
        right: TimelineItem,
        message: str,
    ) -> None:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            message,
            entity_id=left.id,
            details={"right_clip_id": right.id},
        )

    def _new_item_id(
        self, *, excluded: set[EntityId] | None = None
    ) -> EntityId:
        existing_ids = {
            item.id for track in self.timeline.tracks for item in track.items
        }
        existing_ids.update(excluded or ())
        while True:
            candidate = str(uuid4())
            if candidate not in existing_ids:
                return candidate

    def _new_av_link_id(self) -> EntityId:
        existing_ids = {link.id for link in self.timeline.av_clip_links}
        while True:
            candidate = str(uuid4())
            if candidate not in existing_ids:
                return candidate
