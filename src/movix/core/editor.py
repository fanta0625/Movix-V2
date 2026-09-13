from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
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
from .time import FrameRate, Time, TimeRange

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


@dataclass(frozen=True, slots=True)
class RippleTrimResult:
    """Result of a ripple trim on a single Clip — the trimmed item and shifted items."""

    trimmed: TimelineItem
    shifted: tuple[TimelineItem, ...]


@dataclass(frozen=True, slots=True)
class RippleTrimLinkedAVResult:
    """Result of a ripple trim on a linked A/V pair."""

    trimmed: LinkedAVClips
    shifted: tuple[TimelineItem, ...]


@dataclass(frozen=True, slots=True)
class RollTrimResult:
    """Result of a roll trim — left Clip extended, right Clip trimmed (or vice versa)."""

    left: TimelineItem
    right: TimelineItem


@dataclass(frozen=True, slots=True)
class RollTrimLinkedAVResult:
    """Result of a roll trim on adjacent linked A/V pairs."""

    left: LinkedAVClips
    right: LinkedAVClips


@dataclass(frozen=True, slots=True)
class SlipResult:
    """Result of a slip — the MediaClip kept its Timeline range."""

    slipped: MediaClip


@dataclass(frozen=True, slots=True)
class SlipLinkedAVResult:
    """Result of a slip on a linked A/V pair."""

    slipped: LinkedAVClips


@dataclass(frozen=True, slots=True)
class SlideResult:
    """Result of a slide — the moved card plus its adjusted neighbours."""

    moved: TimelineItem
    left: TimelineItem
    right: TimelineItem


@dataclass(frozen=True, slots=True)
class SlideLinkedAVResult:
    """Result of a slide on a linked A/V card."""

    moved: LinkedAVClips
    adjusted: tuple[TimelineItem, ...]


@dataclass(frozen=True, slots=True)
class LinkedAVSplitIds:
    right_video_clip_id: EntityId
    right_audio_clip_id: EntityId
    right_link_id: EntityId

    def __post_init__(self) -> None:
        video_id = validate_entity_id(self.right_video_clip_id)
        audio_id = validate_entity_id(self.right_audio_clip_id)
        validate_entity_id(self.right_link_id)
        if video_id == audio_id:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Linked split right-side Clip IDs must be distinct",
                entity_id=video_id,
                details={
                    "right_video_clip_id": video_id,
                    "right_audio_clip_id": audio_id,
                },
            )


@dataclass(frozen=True, slots=True)
class LinkedAVSplitResult:
    left: LinkedAVClips
    right: LinkedAVClips


@dataclass(frozen=True, slots=True)
class ClipMove:
    """One explicit Timeline placement change inside an atomic move batch."""

    clip_id: EntityId
    new_start: Time
    target_track_id: EntityId | None = None

    def __post_init__(self) -> None:
        validate_entity_id(self.clip_id)
        if not isinstance(self.new_start, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "ClipMove new_start must be a Time",
                details={"new_start": repr(self.new_start)},
            )
        if self.target_track_id is not None:
            validate_entity_id(self.target_track_id)


@dataclass(frozen=True, slots=True)
class _LocatedLinkedAV:
    timeline: Timeline
    link: AVClipLink
    video_track: Track
    video: MediaClip
    video_stream: VideoStream
    audio_track: Track
    audio: MediaClip
    audio_stream: AudioStream


def _validate_media_clip_for_edit_rate(
    *,
    timeline_id: EntityId,
    edit_rate: FrameRate,
    track: Track,
    stream: VideoStream | AudioStream,
    clip: MediaClip,
) -> None:
    if isinstance(stream, VideoStream):
        if track.kind != TrackKind.VIDEO:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Video stream requires a video Track",
                entity_id=clip.id,
                path=f"timelines.{timeline_id}.tracks.{track.id}",
            )
        if not edit_rate.is_aligned(
            clip.timeline_range.start
        ) or not edit_rate.is_aligned(clip.timeline_range.end):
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
            if not stream.frame_rate.is_compatible_with(edit_rate):
                raise CoreError(
                    ErrorCode.CONFORM_REQUIRED,
                    "Incompatible source and Timeline frame rates require conform",
                    entity_id=clip.id,
                    details={
                        "source_rate": repr(stream.frame_rate),
                        "edit_rate": repr(edit_rate),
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
                path=f"timelines.{timeline_id}.tracks.{track.id}",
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


def _validate_text_clip_for_edit_rate(
    *,
    timeline_id: EntityId,
    edit_rate: FrameRate,
    track: Track,
    clip: TextClip,
) -> None:
    if track.kind != TrackKind.SUBTITLE:
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "TextClip requires a subtitle Track",
            entity_id=clip.id,
            path=f"timelines.{timeline_id}.tracks.{track.id}",
        )
    if not edit_rate.is_aligned(
        clip.timeline_range.start
    ) or not edit_rate.is_aligned(clip.timeline_range.end):
        raise CoreError(
            ErrorCode.FRAME_MISALIGNED,
            "Text Clip timeline boundaries must align to edit_rate",
            entity_id=clip.id,
            path="timeline_range",
        )


class _TimelineEditorAlgorithms:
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

    def _read_edit_rate(self) -> FrameRate:
        return self.timeline.edit_rate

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
            edit_rate=current.edit_rate,
            tracks=tracks,
            metadata=current.metadata,
            av_clip_links=av_clip_links,
        )

    def add_track(
        self,
        *,
        name: str,
        kind: TrackKind,
        index: int | None = None,
        track_id: EntityId | None = None,
        metadata: Metadata | None = None,
        locked: bool = False,
        sync_locked: bool = True,
        muted: bool = False,
        soloed: bool = False,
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
            locked=locked,
            sync_locked=sync_locked,
            muted=muted,
            soloed=soloed,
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

    def reorder_track(self, track_id: EntityId, target_ordinal: int) -> Track:
        timeline = self.timeline
        track = timeline.get_track(track_id)
        kind_indices = [
            index
            for index, value in enumerate(timeline.tracks)
            if value.kind == track.kind
        ]
        same_kind_count = len(kind_indices)
        if (
            isinstance(target_ordinal, bool)
            or not isinstance(target_ordinal, int)
            or target_ordinal < 0
            or target_ordinal >= same_kind_count
        ):
            raise CoreError(
                ErrorCode.INVALID_TRACK_ORDER,
                "Track kind ordinal is outside the valid range",
                entity_id=track.id,
                details={
                    "target_ordinal": repr(target_ordinal),
                    "same_kind_count": same_kind_count,
                    "kind": track.kind.value,
                },
            )
        old_ordinal = next(
            ordinal
            for ordinal, index in enumerate(kind_indices)
            if timeline.tracks[index].id == track.id
        )
        if old_ordinal == target_ordinal:
            return track

        kind_tracks = [timeline.tracks[index] for index in kind_indices]
        kind_tracks.pop(old_ordinal)
        kind_tracks.insert(target_ordinal, track)
        tracks = list(timeline.tracks)
        for index, value in zip(kind_indices, kind_tracks, strict=True):
            tracks[index] = value
        self._commit_tracks(tracks)
        return track

    def rename_track(self, track_id: EntityId, new_name: str) -> Track:
        timeline = self.timeline
        track = timeline.get_track(track_id)
        renamed = Track(
            id=track.id,
            name=new_name,
            kind=track.kind,
            items=track.items,
            metadata=track.metadata,
            locked=track.locked,
            sync_locked=track.sync_locked,
            muted=track.muted,
            soloed=track.soloed,
        )
        if renamed == track:
            return track
        self._commit_track_updates({track.id: renamed})
        return renamed

    def set_track_lock(self, track_id: EntityId, locked: bool) -> Track:
        if not isinstance(locked, bool):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track locked must be a boolean",
                details={"locked": repr(locked)},
            )
        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.locked == locked:
            return track
        updated = Track(
            id=track.id,
            name=track.name,
            kind=track.kind,
            items=track.items,
            metadata=track.metadata,
            locked=locked,
            sync_locked=track.sync_locked,
            muted=track.muted,
            soloed=track.soloed,
        )
        self._commit_track_updates({track.id: updated})
        return updated

    def set_track_sync_lock(self, track_id: EntityId, sync_locked: bool) -> Track:
        if not isinstance(sync_locked, bool):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track sync_locked must be a boolean",
                details={"sync_locked": repr(sync_locked)},
            )
        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.sync_locked == sync_locked:
            return track
        updated = Track(
            id=track.id,
            name=track.name,
            kind=track.kind,
            items=track.items,
            metadata=track.metadata,
            locked=track.locked,
            sync_locked=sync_locked,
            muted=track.muted,
            soloed=track.soloed,
        )
        self._commit_track_updates({track.id: updated})
        return updated

    def _require_audio_track_kind(self, track: Track, *, operation: str) -> None:
        if track.kind is not TrackKind.AUDIO:
            timeline = self.timeline
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Audio mix controls only apply to Audio Tracks",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"track_kind": track.kind.value, "operation": operation},
            )

    def _require_track_unlocked_for_mix(
        self, track: Track, *, operation: str
    ) -> None:
        if track.locked:
            timeline = self.timeline
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Locked Track cannot be edited",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"reason": "track_locked", "operation": operation},
            )

    def set_track_mute(self, track_id: EntityId, muted: bool) -> Track:
        if not isinstance(muted, bool):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track muted must be a boolean",
                details={"muted": repr(muted)},
            )
        track = self.timeline.get_track(track_id)
        self._require_audio_track_kind(track, operation="track_mute")
        if track.muted == muted:
            return track
        self._require_track_unlocked_for_mix(track, operation="track_mute")
        updated = Track(
            id=track.id,
            name=track.name,
            kind=track.kind,
            items=track.items,
            metadata=track.metadata,
            locked=track.locked,
            sync_locked=track.sync_locked,
            muted=muted,
            soloed=track.soloed,
        )
        self._commit_track_updates({track.id: updated})
        return updated

    def set_track_solo(self, track_id: EntityId, soloed: bool) -> Track:
        if not isinstance(soloed, bool):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track soloed must be a boolean",
                details={"soloed": repr(soloed)},
            )
        track = self.timeline.get_track(track_id)
        self._require_audio_track_kind(track, operation="track_solo")
        if track.soloed == soloed:
            return track
        self._require_track_unlocked_for_mix(track, operation="track_solo")
        updated = Track(
            id=track.id,
            name=track.name,
            kind=track.kind,
            items=track.items,
            metadata=track.metadata,
            locked=track.locked,
            sync_locked=track.sync_locked,
            muted=track.muted,
            soloed=soloed,
        )
        self._commit_track_updates({track.id: updated})
        return updated

    def set_clip_mute(self, clip_id: EntityId, muted: bool) -> MediaClip:
        if not isinstance(muted, bool):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "MediaClip muted must be a boolean",
                details={"muted": repr(muted)},
            )
        timeline, track, item = self._locate_item(clip_id)
        if not isinstance(item, MediaClip):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Clip mute only applies to Audio Track Clips",
                entity_id=item.id,
                path=f"timelines.{timeline.id}.items.{item.id}",
                details={"operation": "clip_mute"},
            )
        self._require_audio_track_kind(track, operation="clip_mute")
        if item.muted == muted:
            return item
        self._require_track_unlocked_for_mix(track, operation="clip_mute")
        updated = MediaClip(
            id=item.id,
            name=item.name,
            asset_id=item.asset_id,
            stream_id=item.stream_id,
            source_range=item.source_range,
            timeline_range=item.timeline_range,
            conform=item.conform,
            metadata=item.metadata,
            muted=muted,
        )
        self._replace_item(track, item.id, (updated,))
        return updated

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
        muted: bool = False,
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
            muted=muted,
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

    def insert_clips(
        self,
        *,
        at: Time,
        asset_id: EntityId,
        source_range: TimeRange,
        video_track_id: EntityId | None = None,
        video_stream_id: EntityId | None = None,
        audio_track_id: EntityId | None = None,
        audio_stream_id: EntityId | None = None,
        shift_track_ids: Sequence[EntityId] | None = None,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_conform: ConformPolicy = ConformPolicy.NONE,
        video_name: str = "",
        audio_name: str = "",
        video_metadata: Metadata | None = None,
        audio_metadata: Metadata | None = None,
    ) -> tuple[TimelineItem, ...]:
        """Atomically insert media clip(s) and shift subsequent items on participating tracks."""
        if not isinstance(at, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Insertion position at must be a Time",
                details={"at": repr(at)},
            )
        if at < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Insertion position at must not be negative",
                details={"at": repr(at)},
            )
        if not isinstance(source_range, TimeRange):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Insertion source_range must be a TimeRange",
                details={"source_range": repr(source_range)},
            )
        if source_range.start < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "source_range start must not be negative",
                path="source_range",
                details={"start": repr(source_range.start)},
            )
        if source_range.duration <= Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "source_range duration must be positive",
                path="source_range",
                details={"duration": repr(source_range.duration)},
            )

        has_video = video_track_id is not None or video_stream_id is not None
        has_audio = audio_track_id is not None or audio_stream_id is not None
        if not has_video and not has_audio:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "insert_clips requires at least one video or audio component",
            )
        if (video_track_id is None) != (video_stream_id is None):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "video_track_id and video_stream_id must both be provided or both be None",
            )
        if (audio_track_id is None) != (audio_stream_id is None):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "audio_track_id and audio_stream_id must both be provided or both be None",
            )

        timeline = self.timeline
        asset = self._project.get_asset(asset_id)
        video_track: Track | None = None
        video_stream: VideoStream | None = None
        audio_track: Track | None = None
        audio_stream: AudioStream | None = None

        if has_video:
            assert video_track_id is not None
            assert video_stream_id is not None
            video_track = timeline.get_track(video_track_id)
            if video_track.kind != TrackKind.VIDEO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_track_id must refer to a Video Track",
                    entity_id=video_track.id,
                    path=f"timelines.{timeline.id}.tracks.{video_track.id}",
                    details={"track_kind": video_track.kind.value},
                )
            v_stream = asset.get_stream(video_stream_id)
            if not isinstance(v_stream, VideoStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_stream_id must refer to a VideoStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{video_stream_id}",
                )
            video_stream = v_stream

        if has_audio:
            assert audio_track_id is not None
            assert audio_stream_id is not None
            audio_track = timeline.get_track(audio_track_id)
            if audio_track.kind != TrackKind.AUDIO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_track_id must refer to an Audio Track",
                    entity_id=audio_track.id,
                    path=f"timelines.{timeline.id}.tracks.{audio_track.id}",
                    details={"track_kind": audio_track.kind.value},
                )
            a_stream = asset.get_stream(audio_stream_id)
            if not isinstance(a_stream, AudioStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_stream_id must refer to an AudioStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{audio_stream_id}",
                )
            audio_stream = a_stream

        if has_video and has_audio:
            assert video_track is not None
            assert audio_track is not None
            if video_track.id == audio_track.id:
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "Video and audio tracks must be distinct",
                    entity_id=video_track.id,
                )

        target_track_ids: set[EntityId] = set()
        if video_track is not None:
            target_track_ids.add(video_track.id)
            if video_track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    f"Target video track {video_track.name or video_track.id} is locked",
                    entity_id=video_track.id,
                    path=f"timelines.{timeline.id}.tracks.{video_track.id}",
                )
        if audio_track is not None:
            target_track_ids.add(audio_track.id)
            if audio_track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    f"Target audio track {audio_track.name or audio_track.id} is locked",
                    entity_id=audio_track.id,
                    path=f"timelines.{timeline.id}.tracks.{audio_track.id}",
                )

        participating_track_ids: set[EntityId] = set(target_track_ids)
        if shift_track_ids is not None:
            for track_id in shift_track_ids:
                track = timeline.get_track(track_id)
                if not track.sync_locked and track.id not in target_track_ids:
                    raise CoreError(
                        ErrorCode.INVALID_OPERATION,
                        f"Track {track.id} has sync_locked=False and is not a target track; it cannot be shifted",
                        entity_id=track.id,
                        path=f"timelines.{timeline.id}.tracks.{track.id}",
                    )
                participating_track_ids.add(track.id)
        else:
            for track in timeline.tracks:
                if track.sync_locked:
                    participating_track_ids.add(track.id)

        delta = source_range.duration
        shifting_item_ids: set[EntityId] = set()
        for track in timeline.tracks:
            if track.id in participating_track_ids:
                has_items_to_shift = False
                for item in track.items:
                    if item.timeline_range.start >= at:
                        shifting_item_ids.add(item.id)
                        has_items_to_shift = True
                if has_items_to_shift and track.locked:
                    raise CoreError(
                        ErrorCode.TRACK_LOCKED,
                        f"Track {track.name or track.id} is locked and cannot shift its clips",
                        entity_id=track.id,
                        path=f"timelines.{timeline.id}.tracks.{track.id}",
                    )

        for item_id in shifting_item_ids:
            link_record = timeline.find_av_clip_link_for_clip(item_id)
            if link_record is not None:
                companion_id = (
                    link_record.audio_clip_id
                    if item_id == link_record.video_clip_id
                    else link_record.video_clip_id
                )
                if companion_id not in shifting_item_ids:
                    raise CoreError(
                        ErrorCode.LINKED_EDIT_REQUIRED,
                        "Linked A/V companion must participate in the same displacement to preserve synchronization",
                        entity_id=item_id,
                        path=f"timelines.{timeline.id}.av_clip_links.{link_record.id}",
                        details={
                            "link_id": link_record.id,
                            "clip_id": item_id,
                            "companion_clip_id": companion_id,
                        },
                    )

        video_clip: MediaClip | None = None
        audio_clip: MediaClip | None = None
        new_link: AVClipLink | None = None

        if has_video:
            assert video_track is not None
            assert video_stream is not None
            v_id = (
                self._new_item_id()
                if video_clip_id is None
                else validate_entity_id(video_clip_id)
            )
            self._ensure_item_id_available(v_id)
            v_local_range = self._local_source_range(
                video_stream, source_range, clip_id=v_id
            )
            v_timeline_range = TimeRange(start=at, duration=source_range.duration)
            video_clip = MediaClip(
                id=v_id,
                name=video_name,
                asset_id=asset.id,
                stream_id=video_stream.id,
                source_range=v_local_range,
                timeline_range=v_timeline_range,
                conform=video_conform,
                metadata=video_metadata,
            )
            self._validate_media_clip(video_track, video_stream, video_clip)

        if has_audio:
            assert audio_track is not None
            assert audio_stream is not None
            excluded = {video_clip.id} if video_clip is not None else set()
            a_id = (
                self._new_item_id(excluded=excluded)
                if audio_clip_id is None
                else validate_entity_id(audio_clip_id)
            )
            self._ensure_item_id_available(a_id)
            a_local_range = self._local_source_range(
                audio_stream, source_range, clip_id=a_id
            )
            a_timeline_range = TimeRange(start=at, duration=source_range.duration)
            audio_clip = MediaClip(
                id=a_id,
                name=audio_name,
                asset_id=asset.id,
                stream_id=audio_stream.id,
                source_range=a_local_range,
                timeline_range=a_timeline_range,
                conform=ConformPolicy.NONE,
                metadata=audio_metadata,
            )
            self._validate_media_clip(audio_track, audio_stream, audio_clip)

        if video_clip is not None and audio_clip is not None:
            if video_clip.id == audio_clip.id:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Linked video and audio Clip IDs must be distinct",
                    entity_id=video_clip.id,
                    path=f"timelines.{timeline.id}.items.{video_clip.id}",
                )
            resolved_link_id = (
                self._new_av_link_id()
                if link_id is None
                else validate_entity_id(link_id)
            )
            self._ensure_av_link_id_available(resolved_link_id)
            new_link = AVClipLink(
                id=resolved_link_id,
                video_clip_id=video_clip.id,
                audio_clip_id=audio_clip.id,
            )

        new_tracks: list[Track] = []
        for track in timeline.tracks:
            new_items: list[TimelineItem] = []
            is_modified = False
            for item in track.items:
                if item.id in shifting_item_ids:
                    is_modified = True
                    new_timeline_range = TimeRange(
                        start=item.timeline_range.start + delta,
                        duration=item.timeline_range.duration,
                    )
                    moved_item = self._copy_item(
                        item, timeline_range=new_timeline_range
                    )
                    new_items.append(moved_item)
                else:
                    new_items.append(item)

            if video_clip is not None and track.id == video_track_id:
                new_items.append(video_clip)
                is_modified = True

            if audio_clip is not None and track.id == audio_track_id:
                new_items.append(audio_clip)
                is_modified = True

            if is_modified:
                new_track = self._copy_track(track, items=new_items)
                new_tracks.append(new_track)
            else:
                new_tracks.append(track)

        new_av_links = (
            (*timeline.av_clip_links, new_link)
            if new_link is not None
            else timeline.av_clip_links
        )
        self._commit_timeline(tracks=tuple(new_tracks), av_clip_links=new_av_links)

        if video_clip is not None and audio_clip is not None:
            return (video_clip, audio_clip)
        elif video_clip is not None:
            return (video_clip,)
        else:
            assert audio_clip is not None
            return (audio_clip,)

    def overwrite_clips(
        self,
        *,
        at: Time,
        asset_id: EntityId,
        source_range: TimeRange,
        video_track_id: EntityId | None = None,
        video_stream_id: EntityId | None = None,
        audio_track_id: EntityId | None = None,
        audio_stream_id: EntityId | None = None,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_conform: ConformPolicy = ConformPolicy.NONE,
        video_name: str = "",
        audio_name: str = "",
        video_metadata: Metadata | None = None,
        audio_metadata: Metadata | None = None,
    ) -> tuple[TimelineItem, ...]:
        """Atomically replace target-track content intersecting one record range.

        Every participating target track is resolved against the *before*
        Timeline in one pass: intersecting items are split into deterministic
        frame-aligned left/right residue (or deleted), then the new clip(s) are
        placed at ``at``. A legal final Timeline is built and committed once, so
        no intermediate per-Clip state is observable and content after the record
        range is never moved. Linked A/V members participate atomically.
        """
        if not isinstance(at, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Overwrite position at must be a Time",
                details={"at": repr(at)},
            )
        if at < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Overwrite position at must not be negative",
                details={"at": repr(at)},
            )
        if not isinstance(source_range, TimeRange):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Overwrite source_range must be a TimeRange",
                details={"source_range": repr(source_range)},
            )
        if source_range.start < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "source_range start must not be negative",
                path="source_range",
                details={"start": repr(source_range.start)},
            )
        if source_range.duration <= Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "source_range duration must be positive",
                path="source_range",
                details={"duration": repr(source_range.duration)},
            )

        has_video = video_track_id is not None or video_stream_id is not None
        has_audio = audio_track_id is not None or audio_stream_id is not None
        if not has_video and not has_audio:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "overwrite_clips requires at least one video or audio component",
            )
        if (video_track_id is None) != (video_stream_id is None):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "video_track_id and video_stream_id must both be provided or both be None",
            )
        if (audio_track_id is None) != (audio_stream_id is None):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "audio_track_id and audio_stream_id must both be provided or both be None",
            )

        timeline = self.timeline
        asset = self._project.get_asset(asset_id)
        video_track: Track | None = None
        video_stream: VideoStream | None = None
        audio_track: Track | None = None
        audio_stream: AudioStream | None = None

        if has_video:
            assert video_track_id is not None
            assert video_stream_id is not None
            video_track = timeline.get_track(video_track_id)
            if video_track.kind != TrackKind.VIDEO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_track_id must refer to a Video Track",
                    entity_id=video_track.id,
                    path=f"timelines.{timeline.id}.tracks.{video_track.id}",
                    details={"track_kind": video_track.kind.value},
                )
            v_stream = asset.get_stream(video_stream_id)
            if not isinstance(v_stream, VideoStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_stream_id must refer to a VideoStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{video_stream_id}",
                )
            video_stream = v_stream

        if has_audio:
            assert audio_track_id is not None
            assert audio_stream_id is not None
            audio_track = timeline.get_track(audio_track_id)
            if audio_track.kind != TrackKind.AUDIO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_track_id must refer to an Audio Track",
                    entity_id=audio_track.id,
                    path=f"timelines.{timeline.id}.tracks.{audio_track.id}",
                    details={"track_kind": audio_track.kind.value},
                )
            a_stream = asset.get_stream(audio_stream_id)
            if not isinstance(a_stream, AudioStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_stream_id must refer to an AudioStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{audio_stream_id}",
                )
            audio_stream = a_stream

        if has_video and has_audio:
            assert video_track is not None
            assert audio_track is not None
            if video_track.id == audio_track.id:
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "Video and audio tracks must be distinct",
                    entity_id=video_track.id,
                )

        edit_rate = self._read_edit_rate()
        record_end = at + source_range.duration
        if not edit_rate.is_aligned(at) or not edit_rate.is_aligned(record_end):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Overwrite record range must align to edit_rate",
                path="record_range",
                details={"at": repr(at), "record_end": repr(record_end)},
            )
        record_range = TimeRange(start=at, duration=source_range.duration)

        target_track_ids: set[EntityId] = set()
        if video_track is not None:
            target_track_ids.add(video_track.id)
        if audio_track is not None:
            target_track_ids.add(audio_track.id)
        for track_id in target_track_ids:
            track = timeline.get_track(track_id)
            if track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    f"Target track {track.name or track.id} is locked",
                    entity_id=track.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                )

        # Collect every item on a patched target track intersecting the record range.
        affected: dict[EntityId, tuple[Track, TimelineItem]] = {}
        for track in timeline.tracks:
            if track.id not in target_track_ids:
                continue
            for item in track.items:
                if record_range.overlaps(item.timeline_range):
                    affected[item.id] = (track, item)

        # Linked members must participate together; a companion off the patched
        # target set cannot be overwritten atomically and rejects the operation.
        for item_id in tuple(affected):
            link = timeline.find_av_clip_link_for_clip(item_id)
            if link is None:
                continue
            companion_id = (
                link.audio_clip_id
                if item_id == link.video_clip_id
                else link.video_clip_id
            )
            if companion_id not in affected:
                raise CoreError(
                    ErrorCode.LINKED_EDIT_REQUIRED,
                    "Linked A/V companion must participate in the same overwrite",
                    entity_id=item_id,
                    path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                    details={
                        "link_id": link.id,
                        "clip_id": item_id,
                        "companion_clip_id": companion_id,
                    },
                )

        for track, item in affected.values():
            if track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    f"Track {track.name or track.id} is locked and cannot be overwritten",
                    entity_id=track.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                    details={"clip_id": item.id},
                )

        generated_item_ids: set[EntityId] = set()
        generated_link_ids: set[EntityId] = {
            link.id for link in timeline.av_clip_links
        }
        if video_clip_id is not None:
            generated_item_ids.add(validate_entity_id(video_clip_id))
        if audio_clip_id is not None:
            generated_item_ids.add(validate_entity_id(audio_clip_id))
        if link_id is not None:
            generated_link_ids.add(validate_entity_id(link_id))

        def next_item_id() -> EntityId:
            value = self._new_item_id(excluded=generated_item_ids)
            generated_item_ids.add(value)
            return value

        def next_link_id() -> EntityId:
            while True:
                candidate = str(uuid4())
                if candidate not in generated_link_ids:
                    generated_link_ids.add(candidate)
                    return candidate

        def left_piece(item: TimelineItem) -> TimelineItem:
            left_duration = record_range.start - item.timeline_range.start
            if isinstance(item, MediaClip):
                return self._copy_item(
                    item,
                    source_range=TimeRange(
                        item.source_range.start,
                        left_duration,
                    ),
                    timeline_range=TimeRange(
                        item.timeline_range.start,
                        left_duration,
                    ),
                )
            return self._copy_item(
                item,
                timeline_range=TimeRange(
                    item.timeline_range.start,
                    left_duration,
                ),
            )

        def right_piece(item: TimelineItem, *, item_id: EntityId) -> TimelineItem:
            offset = record_range.end - item.timeline_range.start
            right_duration = item.timeline_range.end - record_range.end
            if isinstance(item, MediaClip):
                return self._copy_item(
                    item,
                    id=item_id,
                    source_range=TimeRange(
                        item.source_range.start + offset,
                        right_duration,
                    ),
                    timeline_range=TimeRange(record_range.end, right_duration),
                )
            return self._copy_item(
                item,
                id=item_id,
                timeline_range=TimeRange(record_range.end, right_duration),
            )

        def keeps_left(item: TimelineItem) -> bool:
            return item.timeline_range.start < record_range.start

        def keeps_right(item: TimelineItem) -> bool:
            return item.timeline_range.end > record_range.end

        removed_ids: set[EntityId] = set()
        additions: dict[EntityId, list[TimelineItem]] = {}
        additional_links: list[AVClipLink] = []

        def add(track_id: EntityId, item: TimelineItem) -> None:
            additions.setdefault(track_id, []).append(item)

        processed_links: set[EntityId] = set()
        for item_id, (track, item) in affected.items():
            link = timeline.find_av_clip_link_for_clip(item_id)
            if link is None:
                keep_left = keeps_left(item)
                keep_right = keeps_right(item)
                if keep_left:
                    add(track.id, left_piece(item))
                if keep_right:
                    add(
                        track.id,
                        right_piece(
                            item,
                            item_id=(next_item_id() if keep_left else item.id),
                        ),
                    )
                removed_ids.add(item.id)
                continue
            if link.id in processed_links:
                continue
            processed_links.add(link.id)
            video_track_ref, video_item = affected[link.video_clip_id]
            audio_track_ref, audio_item = affected[link.audio_clip_id]
            if video_item.timeline_range != audio_item.timeline_range:
                raise CoreError(
                    ErrorCode.INVALID_AV_LINK,
                    "Linked A/V members must share one Timeline range for overwrite",
                    entity_id=link.id,
                    path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                )
            video_left = keeps_left(video_item)
            audio_left = keeps_left(audio_item)
            video_right = keeps_right(video_item)
            audio_right = keeps_right(audio_item)
            if video_left != audio_left or video_right != audio_right:
                raise CoreError(
                    ErrorCode.INVALID_AV_LINK,
                    "Linked A/V members must resolve to one overwrite residue",
                    entity_id=link.id,
                    path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                )
            split_pair = video_left and video_right
            if video_left:
                add(video_track_ref.id, left_piece(video_item))
                add(audio_track_ref.id, left_piece(audio_item))
            if video_right:
                new_video_id = next_item_id() if split_pair else video_item.id
                new_audio_id = next_item_id() if split_pair else audio_item.id
                add(
                    video_track_ref.id,
                    right_piece(video_item, item_id=new_video_id),
                )
                add(
                    audio_track_ref.id,
                    right_piece(audio_item, item_id=new_audio_id),
                )
                if split_pair:
                    additional_links.append(
                        AVClipLink(
                            id=next_link_id(),
                            video_clip_id=new_video_id,
                            audio_clip_id=new_audio_id,
                        )
                    )
            removed_ids.add(video_item.id)
            removed_ids.add(audio_item.id)

        video_clip: MediaClip | None = None
        audio_clip: MediaClip | None = None
        if has_video:
            assert video_track is not None
            assert video_stream is not None
            v_id = (
                next_item_id()
                if video_clip_id is None
                else validate_entity_id(video_clip_id)
            )
            self._ensure_item_id_available(v_id)
            v_local_range = self._local_source_range(
                video_stream, source_range, clip_id=v_id
            )
            video_clip = MediaClip(
                id=v_id,
                name=video_name,
                asset_id=asset.id,
                stream_id=video_stream.id,
                source_range=v_local_range,
                timeline_range=record_range,
                conform=video_conform,
                metadata=video_metadata,
            )
            self._validate_media_clip(video_track, video_stream, video_clip)
            add(video_track.id, video_clip)

        if has_audio:
            assert audio_track is not None
            assert audio_stream is not None
            a_id = (
                next_item_id()
                if audio_clip_id is None
                else validate_entity_id(audio_clip_id)
            )
            self._ensure_item_id_available(a_id)
            a_local_range = self._local_source_range(
                audio_stream, source_range, clip_id=a_id
            )
            audio_clip = MediaClip(
                id=a_id,
                name=audio_name,
                asset_id=asset.id,
                stream_id=audio_stream.id,
                source_range=a_local_range,
                timeline_range=record_range,
                conform=ConformPolicy.NONE,
                metadata=audio_metadata,
            )
            self._validate_media_clip(audio_track, audio_stream, audio_clip)
            add(audio_track.id, audio_clip)

        if video_clip is not None and audio_clip is not None:
            resolved_link_id = (
                next_link_id()
                if link_id is None
                else validate_entity_id(link_id)
            )
            self._ensure_av_link_id_available(resolved_link_id)
            additional_links.append(
                AVClipLink(
                    id=resolved_link_id,
                    video_clip_id=video_clip.id,
                    audio_clip_id=audio_clip.id,
                )
            )

        new_tracks: list[Track] = []
        for track in timeline.tracks:
            extra_items = additions.get(track.id)
            if extra_items or any(
                item.id in removed_ids for item in track.items
            ):
                remaining = [
                    item for item in track.items if item.id not in removed_ids
                ]
                remaining.extend(extra_items or ())
                new_tracks.append(self._copy_track(track, items=remaining))
            else:
                new_tracks.append(track)

        present_ids = {
            item.id for track in new_tracks for item in track.items
        }
        final_links = tuple(
            link
            for link in (*timeline.av_clip_links, *additional_links)
            if link.video_clip_id in present_ids
            and link.audio_clip_id in present_ids
        )
        self._commit_timeline(
            tracks=tuple(new_tracks),
            av_clip_links=final_links,
        )

        if video_clip is not None and audio_clip is not None:
            return (video_clip, audio_clip)
        if video_clip is not None:
            return (video_clip,)
        assert audio_clip is not None
        return (audio_clip,)

    def move_linked_av(
        self,
        link_id: EntityId,
        *,
        new_start: Time,
        target_video_track_id: EntityId | None = None,
        target_audio_track_id: EntityId | None = None,
    ) -> LinkedAVClips:
        if not isinstance(new_start, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Linked A/V new_start must be a Time",
                details={"new_start": repr(new_start)},
            )
        resolved_video_track_id = (
            None
            if target_video_track_id is None
            else validate_entity_id(target_video_track_id)
        )
        resolved_audio_track_id = (
            None
            if target_audio_track_id is None
            else validate_entity_id(target_audio_track_id)
        )
        located = self._locate_linked_av(link_id)
        video_track = (
            located.video_track
            if resolved_video_track_id is None
            else located.timeline.get_track(resolved_video_track_id)
        )
        audio_track = (
            located.audio_track
            if resolved_audio_track_id is None
            else located.timeline.get_track(resolved_audio_track_id)
        )
        self._ensure_linked_track_kind(
            located,
            video_track,
            expected=TrackKind.VIDEO,
            clip_id=located.video.id,
        )
        self._ensure_linked_track_kind(
            located,
            audio_track,
            expected=TrackKind.AUDIO,
            clip_id=located.audio.id,
        )

        timeline_range = TimeRange(
            start=new_start,
            duration=located.video.timeline_range.duration,
        )
        video = cast(
            MediaClip,
            self._copy_item(located.video, timeline_range=timeline_range),
        )
        audio = cast(
            MediaClip,
            self._copy_item(located.audio, timeline_range=timeline_range),
        )
        self._validate_existing_media_clip(video_track, video)
        self._validate_existing_media_clip(audio_track, audio)
        tracks = self._candidate_linked_tracks(
            located.timeline,
            remove_item_ids={located.video.id, located.audio.id},
            additions={
                video_track.id: (video,),
                audio_track.id: (audio,),
            },
        )
        self._commit_timeline(
            tracks=tracks,
            av_clip_links=located.timeline.av_clip_links,
        )
        return LinkedAVClips(link=located.link, video=video, audio=audio)

    def trim_linked_av_start(
        self,
        link_id: EntityId,
        new_start: Time,
    ) -> LinkedAVClips:
        if not isinstance(new_start, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Linked A/V trim start must be a Time",
                details={"new_start": repr(new_start)},
            )
        located = self._locate_linked_av(link_id)
        if new_start >= located.video.timeline_range.end:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Linked trim_start must remain before the pair end",
                entity_id=located.link.id,
                details=self._linked_details(located),
            )

        delta = new_start - located.video.timeline_range.start
        duration = located.video.timeline_range.duration - delta
        timeline_range = TimeRange(start=new_start, duration=duration)
        video_source_range = TimeRange(
            start=located.video.source_range.start + delta,
            duration=duration,
        )
        audio_source_range = TimeRange(
            start=located.audio.source_range.start + delta,
            duration=duration,
        )
        self._ensure_linked_source_range_available(
            located,
            located.video_stream,
            video_source_range,
            clip_id=located.video.id,
        )
        self._ensure_linked_source_range_available(
            located,
            located.audio_stream,
            audio_source_range,
            clip_id=located.audio.id,
        )
        video = cast(
            MediaClip,
            self._copy_item(
                located.video,
                source_range=video_source_range,
                timeline_range=timeline_range,
            ),
        )
        audio = cast(
            MediaClip,
            self._copy_item(
                located.audio,
                source_range=audio_source_range,
                timeline_range=timeline_range,
            ),
        )
        self._validate_existing_media_clip(located.video_track, video)
        self._validate_existing_media_clip(located.audio_track, audio)
        tracks = self._candidate_linked_tracks(
            located.timeline,
            remove_item_ids={located.video.id, located.audio.id},
            additions={
                located.video_track.id: (video,),
                located.audio_track.id: (audio,),
            },
        )
        self._commit_timeline(
            tracks=tracks,
            av_clip_links=located.timeline.av_clip_links,
        )
        return LinkedAVClips(link=located.link, video=video, audio=audio)

    def trim_linked_av_end(
        self,
        link_id: EntityId,
        new_end: Time,
    ) -> LinkedAVClips:
        if not isinstance(new_end, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Linked A/V trim end must be a Time",
                details={"new_end": repr(new_end)},
            )
        located = self._locate_linked_av(link_id)
        if new_end <= located.video.timeline_range.start:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Linked trim_end must remain after the pair start",
                entity_id=located.link.id,
                details=self._linked_details(located),
            )

        duration = new_end - located.video.timeline_range.start
        timeline_range = TimeRange(
            start=located.video.timeline_range.start,
            duration=duration,
        )
        video_source_range = TimeRange(
            start=located.video.source_range.start,
            duration=duration,
        )
        audio_source_range = TimeRange(
            start=located.audio.source_range.start,
            duration=duration,
        )
        self._ensure_linked_source_range_available(
            located,
            located.video_stream,
            video_source_range,
            clip_id=located.video.id,
        )
        self._ensure_linked_source_range_available(
            located,
            located.audio_stream,
            audio_source_range,
            clip_id=located.audio.id,
        )
        video = cast(
            MediaClip,
            self._copy_item(
                located.video,
                source_range=video_source_range,
                timeline_range=timeline_range,
            ),
        )
        audio = cast(
            MediaClip,
            self._copy_item(
                located.audio,
                source_range=audio_source_range,
                timeline_range=timeline_range,
            ),
        )
        self._validate_existing_media_clip(located.video_track, video)
        self._validate_existing_media_clip(located.audio_track, audio)
        tracks = self._candidate_linked_tracks(
            located.timeline,
            remove_item_ids={located.video.id, located.audio.id},
            additions={
                located.video_track.id: (video,),
                located.audio_track.id: (audio,),
            },
        )
        self._commit_timeline(
            tracks=tracks,
            av_clip_links=located.timeline.av_clip_links,
        )
        return LinkedAVClips(link=located.link, video=video, audio=audio)

    def split_linked_av(
        self,
        link_id: EntityId,
        at: Time,
        *,
        right_ids: LinkedAVSplitIds | None = None,
    ) -> LinkedAVSplitResult:
        if not isinstance(at, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Linked A/V split position must be a Time",
                details={"at": repr(at)},
            )
        resolved_right_ids = self._resolve_linked_split_ids(right_ids)
        located = self._locate_linked_av(link_id)
        if not located.video.timeline_range.contains_strict(at):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Split position must be strictly inside the linked pair",
                entity_id=located.link.id,
                details={**self._linked_details(located), "at": repr(at)},
            )

        offset = at - located.video.timeline_range.start
        right_duration = located.video.timeline_range.duration - offset
        left_timeline_range = TimeRange(
            start=located.video.timeline_range.start,
            duration=offset,
        )
        right_timeline_range = TimeRange(start=at, duration=right_duration)
        left_video = cast(
            MediaClip,
            self._copy_item(
                located.video,
                source_range=TimeRange(
                    start=located.video.source_range.start,
                    duration=offset,
                ),
                timeline_range=left_timeline_range,
            ),
        )
        right_video = cast(
            MediaClip,
            self._copy_item(
                located.video,
                id=resolved_right_ids.right_video_clip_id,
                source_range=TimeRange(
                    start=located.video.source_range.start + offset,
                    duration=right_duration,
                ),
                timeline_range=right_timeline_range,
            ),
        )
        left_audio = cast(
            MediaClip,
            self._copy_item(
                located.audio,
                source_range=TimeRange(
                    start=located.audio.source_range.start,
                    duration=offset,
                ),
                timeline_range=left_timeline_range,
            ),
        )
        right_audio = cast(
            MediaClip,
            self._copy_item(
                located.audio,
                id=resolved_right_ids.right_audio_clip_id,
                source_range=TimeRange(
                    start=located.audio.source_range.start + offset,
                    duration=right_duration,
                ),
                timeline_range=right_timeline_range,
            ),
        )
        for track, clip in (
            (located.video_track, left_video),
            (located.video_track, right_video),
            (located.audio_track, left_audio),
            (located.audio_track, right_audio),
        ):
            self._validate_existing_media_clip(track, clip)

        right_link = AVClipLink(
            id=resolved_right_ids.right_link_id,
            video_clip_id=right_video.id,
            audio_clip_id=right_audio.id,
        )
        tracks = self._candidate_linked_tracks(
            located.timeline,
            remove_item_ids={located.video.id, located.audio.id},
            additions={
                located.video_track.id: (left_video, right_video),
                located.audio_track.id: (left_audio, right_audio),
            },
        )
        self._commit_timeline(
            tracks=tracks,
            av_clip_links=(*located.timeline.av_clip_links, right_link),
        )
        return LinkedAVSplitResult(
            left=LinkedAVClips(
                link=located.link,
                video=left_video,
                audio=left_audio,
            ),
            right=LinkedAVClips(
                link=right_link,
                video=right_video,
                audio=right_audio,
            ),
        )

    def merge_linked_av_split(
        self,
        left_link_id: EntityId,
        right_link_id: EntityId,
    ) -> LinkedAVClips:
        left_id = validate_entity_id(left_link_id)
        right_id = validate_entity_id(right_link_id)
        if left_id == right_id:
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "Linked split merge requires two distinct links",
                entity_id=left_id,
                details={"left_link_id": left_id, "right_link_id": right_id},
            )
        left = self._locate_linked_av(left_id)
        right = self._locate_linked_av(right_id)
        self._ensure_linked_split_compatible(left, right)

        duration = (
            left.video.timeline_range.duration
            + right.video.timeline_range.duration
        )
        timeline_range = TimeRange(
            start=left.video.timeline_range.start,
            duration=duration,
        )
        video = cast(
            MediaClip,
            self._copy_item(
                left.video,
                source_range=TimeRange(
                    start=left.video.source_range.start,
                    duration=duration,
                ),
                timeline_range=timeline_range,
            ),
        )
        audio = cast(
            MediaClip,
            self._copy_item(
                left.audio,
                source_range=TimeRange(
                    start=left.audio.source_range.start,
                    duration=duration,
                ),
                timeline_range=timeline_range,
            ),
        )
        self._validate_existing_media_clip(left.video_track, video)
        self._validate_existing_media_clip(left.audio_track, audio)
        tracks = self._candidate_linked_tracks(
            left.timeline,
            remove_item_ids={
                left.video.id,
                left.audio.id,
                right.video.id,
                right.audio.id,
            },
            additions={
                left.video_track.id: (video,),
                left.audio_track.id: (audio,),
            },
        )
        self._commit_timeline(
            tracks=tracks,
            av_clip_links=tuple(
                link
                for link in left.timeline.av_clip_links
                if link.id != right.link.id
            ),
        )
        return LinkedAVClips(link=left.link, video=video, audio=audio)

    def delete_linked_av(self, link_id: EntityId) -> LinkedAVClips:
        located = self._locate_linked_av(link_id)
        deleted = LinkedAVClips(
            link=located.link,
            video=located.video,
            audio=located.audio,
        )
        tracks = self._candidate_linked_tracks(
            located.timeline,
            remove_item_ids={located.video.id, located.audio.id},
            additions={},
        )
        self._commit_timeline(
            tracks=tracks,
            av_clip_links=tuple(
                link
                for link in located.timeline.av_clip_links
                if link.id != located.link.id
            ),
        )
        return deleted

    def unlink_av_clips(self, link_id: EntityId) -> AVClipLink:
        """Remove one exact ``AVClipLink`` while keeping both member Clips."""

        located = self._locate_linked_av(link_id)
        self._commit_av_clip_links(
            link
            for link in located.timeline.av_clip_links
            if link.id != located.link.id
        )
        return located.link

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

    def move_clips(
        self,
        moves: Sequence[ClipMove],
    ) -> tuple[TimelineItem, ...]:
        """Relocate a complete move set through one final-state Timeline.

        Every participant is removed from the ``before`` Timeline before any
        placement is validated, so a legal final layout can never be rejected
        by a transient intermediate overlap.  All participants share one
        validation and one commit, producing exactly one final Timeline.
        """

        try:
            requested = tuple(moves)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "moves must be a sequence of ClipMove values",
            ) from error
        if not requested:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "move_clips requires at least one ClipMove",
            )
        if any(not isinstance(move, ClipMove) for move in requested):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "moves must contain only ClipMove values",
            )
        requested_ids = [move.clip_id for move in requested]
        if len(set(requested_ids)) != len(requested_ids):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "move_clips requires unique participant Clip IDs",
            )

        timeline = self.timeline
        participant_ids = set(requested_ids)
        located: list[tuple[ClipMove, Track, TimelineItem]] = []
        for move in requested:
            _, source_track, item = self._locate_item(move.clip_id)
            link = timeline.find_av_clip_link_for_clip(move.clip_id)
            if link is not None:
                companion_id = (
                    link.audio_clip_id
                    if move.clip_id == link.video_clip_id
                    else link.video_clip_id
                )
                if companion_id not in participant_ids:
                    raise CoreError(
                        ErrorCode.LINKED_EDIT_REQUIRED,
                        "Linked A/V members must be moved in the same batch",
                        entity_id=move.clip_id,
                        path=(
                            f"timelines.{timeline.id}.av_clip_links.{link.id}"
                        ),
                        details={
                            "link_id": link.id,
                            "clip_id": move.clip_id,
                            "companion_clip_id": companion_id,
                        },
                    )
            if move.new_start < Time.zero():
                raise CoreError(
                    ErrorCode.INVALID_TIME,
                    "Clip new_start must not be negative",
                    entity_id=move.clip_id,
                )
            located.append((move, source_track, item))

        additions: dict[EntityId, list[TimelineItem]] = {}
        results: list[TimelineItem] = []
        for move, source_track, item in located:
            target_track = (
                source_track
                if move.target_track_id is None
                else timeline.get_track(move.target_track_id)
            )
            moved = self._copy_item(
                item,
                timeline_range=TimeRange(
                    start=move.new_start,
                    duration=item.timeline_range.duration,
                ),
            )
            if isinstance(moved, MediaClip):
                self._validate_existing_media_clip(target_track, moved)
            else:
                self._validate_existing_text_clip(target_track, moved)
            additions.setdefault(target_track.id, []).append(moved)
            results.append(moved)

        tracks = tuple(
            self._copy_track(
                track,
                items=(
                    *(
                        value
                        for value in track.items
                        if value.id not in participant_ids
                    ),
                    *additions.get(track.id, ()),
                ),
            )
            if additions.get(track.id)
            or any(value.id in participant_ids for value in track.items)
            else track
            for track in timeline.tracks
        )
        self._commit_timeline(
            tracks=tracks,
            av_clip_links=timeline.av_clip_links,
        )
        return tuple(results)

    # ------------------------------------------------------------------ ripple trim

    def ripple_trim_start(
        self,
        clip_id: EntityId,
        new_start: Time,
        *,
        shift_track_ids: Sequence[EntityId] | None = None,
    ) -> RippleTrimResult:
        """Trim a single Clip's start and shift subsequent Clips on participating tracks.

        *shift_track_ids* lists every Track whose subsequent Clips must shift by
        the same delta.  Locked Tracks in that set cause an immediate rejection.
        The primary Clip's Track is always implicitly included.
        """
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
                "ripple_trim_start must remain before the Clip end",
                entity_id=item.id,
            )
        # Ripple head trim: the source in-point advances by delta; the Clip's
        # timeline start stays flush with its predecessor; its tail and every
        # downstream Clip shift by -delta so no gap is created at the head.
        delta = new_start - item.timeline_range.start
        shift = Time.zero() - delta
        old_end = item.timeline_range.end
        duration = item.timeline_range.duration - delta
        if isinstance(item, MediaClip):
            trimmed = self._copy_item(
                item,
                source_range=TimeRange(
                    start=item.source_range.start + delta,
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

        timeline = self.timeline
        participating_track_ids = self._resolve_ripple_participants(
            primary_track_ids=(track.id,),
            shift_track_ids=shift_track_ids,
            threshold=old_end,
            operation="ripple_trim",
        )

        track_updates: dict[EntityId, list[TimelineItem]] = {}
        for tid in participating_track_ids:
            t = timeline.get_track(tid)
            updated_items: list[TimelineItem] = []
            for it in t.items:
                if tid == track.id and it.id == item.id:
                    updated_items.append(trimmed)
                elif it.timeline_range.start >= old_end:
                    shifted_item = self._copy_item(
                        it,
                        timeline_range=TimeRange(
                            start=it.timeline_range.start + shift,
                            duration=it.timeline_range.duration,
                        ),
                    )
                    updated_items.append(shifted_item)
                else:
                    updated_items.append(it)
            track_updates[tid] = updated_items

        updated_tracks = [
            self._copy_track(
                t,
                items=track_updates.get(t.id, list(t.items)),
            )
            if t.id in track_updates
            else t
            for t in timeline.tracks
        ]
        self._commit_timeline(
            tracks=tuple(updated_tracks),
            av_clip_links=timeline.av_clip_links,
        )
        shifted = tuple(
            it
            for tid in participating_track_ids
            for it in track_updates[tid]
            if it.id != item.id and it.timeline_range.start >= old_end + shift
        )
        return RippleTrimResult(trimmed=trimmed, shifted=shifted)

    def ripple_trim_end(
        self,
        clip_id: EntityId,
        new_end: Time,
        *,
        shift_track_ids: Sequence[EntityId] | None = None,
    ) -> RippleTrimResult:
        """Trim a single Clip's end and shift subsequent Clips on participating tracks."""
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
                "ripple_trim_end must remain after the Clip start",
                entity_id=item.id,
            )
        old_end = item.timeline_range.end
        delta = new_end - old_end  # negative = trim inward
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

        timeline = self.timeline
        participating_track_ids = self._resolve_ripple_participants(
            primary_track_ids=(track.id,),
            shift_track_ids=shift_track_ids,
            threshold=old_end,
            operation="ripple_trim",
        )

        track_updates: dict[EntityId, list[TimelineItem]] = {}
        for tid in participating_track_ids:
            t = timeline.get_track(tid)
            updated_items: list[TimelineItem] = []
            for it in t.items:
                if tid == track.id and it.id == item.id:
                    updated_items.append(trimmed)
                elif it.timeline_range.start >= old_end:
                    # Subsequent: shift by delta
                    shifted_item = self._copy_item(
                        it,
                        timeline_range=TimeRange(
                            start=it.timeline_range.start + delta,
                            duration=it.timeline_range.duration,
                        ),
                    )
                    updated_items.append(shifted_item)
                else:
                    updated_items.append(it)
            track_updates[tid] = updated_items

        updated_tracks = [
            self._copy_track(
                t,
                items=track_updates.get(t.id, list(t.items)),
            )
            if t.id in track_updates
            else t
            for t in timeline.tracks
        ]
        self._commit_timeline(
            tracks=tuple(updated_tracks),
            av_clip_links=timeline.av_clip_links,
        )
        shifted = tuple(
            it
            for tid in participating_track_ids
            for it in track_updates[tid]
            if it.id != item.id
            and it.timeline_range.start >= old_end + delta
        )
        return RippleTrimResult(trimmed=trimmed, shifted=shifted)

    def ripple_trim_linked_av_start(
        self,
        link_id: EntityId,
        new_start: Time,
        *,
        shift_track_ids: Sequence[EntityId] | None = None,
    ) -> RippleTrimLinkedAVResult:
        """Ripple-trim the start of a linked A/V pair."""
        if not isinstance(new_start, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Linked A/V ripple trim start must be a Time",
                details={"new_start": repr(new_start)},
            )
        located = self._locate_linked_av(link_id)
        if new_start >= located.video.timeline_range.end:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Linked ripple_trim_start must remain before the pair end",
                entity_id=located.link.id,
                details=self._linked_details(located),
            )

        delta = new_start - located.video.timeline_range.start
        shift = Time.zero() - delta
        old_end = located.video.timeline_range.end
        duration = located.video.timeline_range.duration - delta
        timeline_range = TimeRange(
            start=located.video.timeline_range.start, duration=duration
        )
        video_source_range = TimeRange(
            start=located.video.source_range.start + delta,
            duration=duration,
        )
        audio_source_range = TimeRange(
            start=located.audio.source_range.start + delta,
            duration=duration,
        )
        self._ensure_linked_source_range_available(
            located, located.video_stream, video_source_range, clip_id=located.video.id
        )
        self._ensure_linked_source_range_available(
            located, located.audio_stream, audio_source_range, clip_id=located.audio.id
        )
        video = cast(
            MediaClip,
            self._copy_item(located.video, source_range=video_source_range, timeline_range=timeline_range),
        )
        audio = cast(
            MediaClip,
            self._copy_item(located.audio, source_range=audio_source_range, timeline_range=timeline_range),
        )
        self._validate_existing_media_clip(located.video_track, video)
        self._validate_existing_media_clip(located.audio_track, audio)

        timeline = located.timeline
        participating_track_ids = self._resolve_ripple_participants(
            primary_track_ids=(
                located.video_track.id,
                located.audio_track.id,
            ),
            shift_track_ids=shift_track_ids,
            threshold=old_end,
            operation="ripple_trim_linked_av",
        )

        clip_end_before = old_end
        pair_ids = {located.video.id, located.audio.id}
        track_updates: dict[EntityId, list[TimelineItem]] = {}
        replacements: dict[EntityId, TimelineItem] = {
            located.video.id: video,
            located.audio.id: audio,
        }
        for tid in participating_track_ids:
            t = timeline.get_track(tid)
            updated_items: list[TimelineItem] = []
            for it in t.items:
                if it.id in pair_ids:
                    updated_items.append(replacements[it.id])
                elif it.timeline_range.start >= clip_end_before:
                    shifted_item = self._copy_item(
                        it,
                        timeline_range=TimeRange(
                            start=it.timeline_range.start + shift,
                            duration=it.timeline_range.duration,
                        ),
                    )
                    updated_items.append(shifted_item)
                else:
                    updated_items.append(it)
            track_updates[tid] = updated_items

        updated_tracks = [
            self._copy_track(t, items=track_updates.get(t.id, list(t.items)))
            if t.id in track_updates
            else t
            for t in timeline.tracks
        ]
        self._commit_timeline(
            tracks=tuple(updated_tracks),
            av_clip_links=located.timeline.av_clip_links,
        )
        shifted = tuple(
            it
            for tid in participating_track_ids
            for it in track_updates[tid]
            if it.id not in pair_ids
            and it.timeline_range.start >= clip_end_before + shift
        )
        return RippleTrimLinkedAVResult(
            trimmed=LinkedAVClips(link=located.link, video=video, audio=audio),
            shifted=shifted,
        )

    def ripple_trim_linked_av_end(
        self,
        link_id: EntityId,
        new_end: Time,
        *,
        shift_track_ids: Sequence[EntityId] | None = None,
    ) -> RippleTrimLinkedAVResult:
        """Ripple-trim the end of a linked A/V pair."""
        if not isinstance(new_end, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Linked A/V ripple trim end must be a Time",
                details={"new_end": repr(new_end)},
            )
        located = self._locate_linked_av(link_id)
        if new_end <= located.video.timeline_range.start:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Linked ripple_trim_end must remain after the pair start",
                entity_id=located.link.id,
                details=self._linked_details(located),
            )

        old_end = located.video.timeline_range.end
        delta = new_end - old_end
        duration = new_end - located.video.timeline_range.start
        timeline_range = TimeRange(start=located.video.timeline_range.start, duration=duration)
        video_source_range = TimeRange(start=located.video.source_range.start, duration=duration)
        audio_source_range = TimeRange(start=located.audio.source_range.start, duration=duration)
        self._ensure_linked_source_range_available(
            located, located.video_stream, video_source_range, clip_id=located.video.id
        )
        self._ensure_linked_source_range_available(
            located, located.audio_stream, audio_source_range, clip_id=located.audio.id
        )
        video = cast(
            MediaClip,
            self._copy_item(located.video, source_range=video_source_range, timeline_range=timeline_range),
        )
        audio = cast(
            MediaClip,
            self._copy_item(located.audio, source_range=audio_source_range, timeline_range=timeline_range),
        )
        self._validate_existing_media_clip(located.video_track, video)
        self._validate_existing_media_clip(located.audio_track, audio)

        timeline = located.timeline
        participating_track_ids = self._resolve_ripple_participants(
            primary_track_ids=(
                located.video_track.id,
                located.audio_track.id,
            ),
            shift_track_ids=shift_track_ids,
            threshold=old_end,
            operation="ripple_trim_linked_av",
        )

        pair_ids = {located.video.id, located.audio.id}
        track_updates: dict[EntityId, list[TimelineItem]] = {}
        replacements: dict[EntityId, TimelineItem] = {
            located.video.id: video,
            located.audio.id: audio,
        }
        for tid in participating_track_ids:
            t = timeline.get_track(tid)
            updated_items: list[TimelineItem] = []
            for it in t.items:
                if it.id in pair_ids:
                    updated_items.append(replacements[it.id])
                elif it.timeline_range.start >= old_end:
                    shifted_item = self._copy_item(
                        it,
                        timeline_range=TimeRange(
                            start=it.timeline_range.start + delta,
                            duration=it.timeline_range.duration,
                        ),
                    )
                    updated_items.append(shifted_item)
                else:
                    updated_items.append(it)
            track_updates[tid] = updated_items

        updated_tracks = [
            self._copy_track(t, items=track_updates.get(t.id, list(t.items)))
            if t.id in track_updates
            else t
            for t in timeline.tracks
        ]
        self._commit_timeline(
            tracks=tuple(updated_tracks),
            av_clip_links=located.timeline.av_clip_links,
        )
        shifted = tuple(
            it
            for tid in participating_track_ids
            for it in track_updates[tid]
            if it.id not in pair_ids
            and it.timeline_range.start >= old_end + delta
        )
        return RippleTrimLinkedAVResult(
            trimmed=LinkedAVClips(link=located.link, video=video, audio=audio),
            shifted=shifted,
        )

    # ------------------------------------------------------------------ roll trim

    def roll_trim(
        self,
        left_clip_id: EntityId,
        right_clip_id: EntityId,
        delta: Time,
    ) -> RollTrimResult:
        """Adjust the shared cut point between two adjacent single Clips.

        *delta* is the change to the left Clip's end (positive = extend left,
        trim right; negative = trim left, extend right).  Both Clips must be
        on the same Track and must be immediately adjacent (left.end == right.start).
        """
        if not isinstance(delta, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "roll_trim delta must be a Time",
                details={"delta": repr(delta)},
            )
        left_track, left_item = self._locate_single_for_roll(left_clip_id)
        right_track, right_item = self._locate_single_for_roll(right_clip_id)
        if left_track.id != right_track.id:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "roll_trim: left and right Clips must be on the same Track",
                entity_id=left_clip_id,
            )
        if left_item.timeline_range.end != right_item.timeline_range.start:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim: Clips must be immediately adjacent (no gap)",
                entity_id=left_clip_id,
                details={
                    "left_end": repr(left_item.timeline_range.end),
                    "right_start": repr(right_item.timeline_range.start),
                },
            )
        if left_track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Locked Track cannot participate in roll trim",
                entity_id=left_track.id,
                path=f"timelines.{self.timeline.id}.tracks.{left_track.id}",
                details={"reason": "track_locked", "operation": "roll_trim"},
            )
        new_cut = left_item.timeline_range.end + delta
        # Enforce minimum 1-frame guard: we rely on caller to clamp to frame grid;
        # here we just enforce structural validity.
        if new_cut <= left_item.timeline_range.start:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim: left Clip would become empty or negative",
                entity_id=left_clip_id,
            )
        if new_cut >= right_item.timeline_range.end:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim: right Clip would become empty or negative",
                entity_id=right_clip_id,
            )
        # Validate source handles for MediaClips
        if isinstance(left_item, MediaClip):
            new_left_duration = new_cut - left_item.timeline_range.start
            left_stream = self._project.get_asset(left_item.asset_id).get_stream(left_item.stream_id)
            if left_stream.duration is not None and left_item.source_range.start + new_left_duration > left_stream.duration:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "roll_trim: left Clip would exceed source duration",
                    entity_id=left_clip_id,
                )
        if isinstance(right_item, MediaClip):
            new_right_duration = right_item.timeline_range.end - new_cut
            right_source_start = right_item.source_range.start - delta
            if right_source_start < Time.zero():
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "roll_trim: right Clip source would begin before zero",
                    entity_id=right_clip_id,
                )

        # Build updated Clips
        left_duration = new_cut - left_item.timeline_range.start
        if isinstance(left_item, MediaClip):
            new_left = cast(
                MediaClip,
                self._copy_item(
                    left_item,
                    source_range=TimeRange(start=left_item.source_range.start, duration=left_duration),
                    timeline_range=TimeRange(start=left_item.timeline_range.start, duration=left_duration),
                ),
            )
        else:
            new_left = self._copy_item(
                left_item,
                timeline_range=TimeRange(start=left_item.timeline_range.start, duration=left_duration),
            )

        right_duration = right_item.timeline_range.end - new_cut
        if isinstance(right_item, MediaClip):
            new_right = cast(
                MediaClip,
                self._copy_item(
                    right_item,
                    source_range=TimeRange(
                        start=right_item.source_range.start + delta,
                        duration=right_duration,
                    ),
                    timeline_range=TimeRange(start=new_cut, duration=right_duration),
                ),
            )
        else:
            new_right = self._copy_item(
                right_item,
                timeline_range=TimeRange(start=new_cut, duration=right_duration),
            )

        # Validate and commit
        if isinstance(new_left, MediaClip):
            self._validate_existing_media_clip(left_track, new_left)
        if isinstance(new_right, MediaClip):
            self._validate_existing_media_clip(right_track, new_right)

        updated_items = [
            new_left if it.id == left_item.id else
            new_right if it.id == right_item.id else
            it
            for it in left_track.items
        ]
        updated_track = self._copy_track(left_track, items=updated_items)
        self._commit_track_updates({left_track.id: updated_track})
        return RollTrimResult(left=new_left, right=new_right)

    def roll_trim_linked_av(
        self,
        left_link_id: EntityId,
        right_link_id: EntityId,
        delta: Time,
    ) -> RollTrimLinkedAVResult:
        """Adjust the shared cut point between two adjacent linked A/V pairs."""
        if not isinstance(delta, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "roll_trim_linked_av delta must be a Time",
                details={"delta": repr(delta)},
            )
        left_loc = self._locate_linked_av(left_link_id)
        right_loc = self._locate_linked_av(right_link_id)

        # Both pairs must be on the same tracks
        if left_loc.video_track.id != right_loc.video_track.id:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "roll_trim_linked_av: both pairs must share the same video Track",
                entity_id=left_link_id,
            )
        if left_loc.audio_track.id != right_loc.audio_track.id:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "roll_trim_linked_av: both pairs must share the same audio Track",
                entity_id=left_link_id,
            )
        # Adjacency check
        if left_loc.video.timeline_range.end != right_loc.video.timeline_range.start:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim_linked_av: pairs must be immediately adjacent on video track",
                entity_id=left_link_id,
            )
        if left_loc.audio.timeline_range.end != right_loc.audio.timeline_range.start:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim_linked_av: pairs must be immediately adjacent on audio track",
                entity_id=left_link_id,
            )
        for track in (left_loc.video_track, left_loc.audio_track):
            if track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Locked Track cannot participate in roll trim",
                    entity_id=track.id,
                    path=f"timelines.{self.timeline.id}.tracks.{track.id}",
                    details={"reason": "track_locked", "operation": "roll_trim_linked_av"},
                )

        new_cut = left_loc.video.timeline_range.end + delta
        if new_cut <= left_loc.video.timeline_range.start:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim_linked_av: left pair would become empty",
                entity_id=left_link_id,
            )
        if new_cut >= right_loc.video.timeline_range.end:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim_linked_av: right pair would become empty",
                entity_id=right_link_id,
            )

        # Source handle validation for video
        if left_loc.video_stream.duration is not None:
            left_v_new_duration = new_cut - left_loc.video.timeline_range.start
            if left_loc.video.source_range.start + left_v_new_duration > left_loc.video_stream.duration:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "roll_trim_linked_av: left video Clip would exceed source duration",
                    entity_id=left_loc.video.id,
                )
        right_v_new_src_start = right_loc.video.source_range.start + delta
        if right_v_new_src_start < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim_linked_av: right video Clip source would begin before zero",
                entity_id=right_loc.video.id,
            )
        # Source handle validation for audio
        if left_loc.audio_stream.duration is not None:
            left_a_new_duration = new_cut - left_loc.audio.timeline_range.start
            if left_loc.audio.source_range.start + left_a_new_duration > left_loc.audio_stream.duration:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "roll_trim_linked_av: left audio Clip would exceed source duration",
                    entity_id=left_loc.audio.id,
                )
        right_a_new_src_start = right_loc.audio.source_range.start + delta
        if right_a_new_src_start < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim_linked_av: right audio Clip source would begin before zero",
                entity_id=right_loc.audio.id,
            )

        # Build new Clips
        left_v_dur = new_cut - left_loc.video.timeline_range.start
        left_a_dur = new_cut - left_loc.audio.timeline_range.start
        right_v_dur = right_loc.video.timeline_range.end - new_cut
        right_a_dur = right_loc.audio.timeline_range.end - new_cut

        new_left_v = cast(MediaClip, self._copy_item(
            left_loc.video,
            source_range=TimeRange(start=left_loc.video.source_range.start, duration=left_v_dur),
            timeline_range=TimeRange(start=left_loc.video.timeline_range.start, duration=left_v_dur),
        ))
        new_left_a = cast(MediaClip, self._copy_item(
            left_loc.audio,
            source_range=TimeRange(start=left_loc.audio.source_range.start, duration=left_a_dur),
            timeline_range=TimeRange(start=left_loc.audio.timeline_range.start, duration=left_a_dur),
        ))
        new_right_v = cast(MediaClip, self._copy_item(
            right_loc.video,
            source_range=TimeRange(start=right_loc.video.source_range.start + delta, duration=right_v_dur),
            timeline_range=TimeRange(start=new_cut, duration=right_v_dur),
        ))
        new_right_a = cast(MediaClip, self._copy_item(
            right_loc.audio,
            source_range=TimeRange(start=right_loc.audio.source_range.start + delta, duration=right_a_dur),
            timeline_range=TimeRange(start=new_cut, duration=right_a_dur),
        ))

        self._validate_existing_media_clip(left_loc.video_track, new_left_v)
        self._validate_existing_media_clip(left_loc.audio_track, new_left_a)
        self._validate_existing_media_clip(right_loc.video_track, new_right_v)
        self._validate_existing_media_clip(right_loc.audio_track, new_right_a)

        all_ids = {left_loc.video.id, left_loc.audio.id, right_loc.video.id, right_loc.audio.id}
        replacements: dict[EntityId, TimelineItem] = {
            left_loc.video.id: new_left_v,
            left_loc.audio.id: new_left_a,
            right_loc.video.id: new_right_v,
            right_loc.audio.id: new_right_a,
        }
        track_ids = list(dict.fromkeys([left_loc.video_track.id, left_loc.audio_track.id]))
        updated_tracks = [
            self._copy_track(
                t,
                items=[replacements.get(it.id, it) for it in t.items],
            )
            if t.id in track_ids
            else t
            for t in self.timeline.tracks
        ]
        self._commit_timeline(
            tracks=tuple(updated_tracks),
            av_clip_links=self.timeline.av_clip_links,
        )
        return RollTrimLinkedAVResult(
            left=LinkedAVClips(link=left_loc.link, video=new_left_v, audio=new_left_a),
            right=LinkedAVClips(link=right_loc.link, video=new_right_v, audio=new_right_a),
        )

    def _locate_single_for_roll(
        self,
        clip_id: EntityId,
    ) -> tuple[Track, TimelineItem]:
        """Locate a Clip and ensure it is not linked (roll requires explicit pair handling)."""
        _, track, item = self._locate_item(clip_id)
        self._ensure_item_not_linked(item.id)
        return track, item

    def _resolve_ripple_participants(
        self,
        *,
        primary_track_ids: Sequence[EntityId],
        shift_track_ids: Sequence[EntityId] | None,
        threshold: Time,
        operation: str,
    ) -> list[EntityId]:
        """Validate locked ripple participation and return the participant list.

        Primary/pair Tracks reject whenever locked because their own Clip is
        being edited.  Secondary shift Tracks reject only when they actually
        hold material at or after *threshold* that would have to move, which
        mirrors the Core ``insert_clips`` sync-lock displacement rule.
        """
        timeline = self.timeline
        primary = tuple(dict.fromkeys(primary_track_ids))
        participants = list(dict.fromkeys([*primary, *(shift_track_ids or ())]))
        for tid in participants:
            track = timeline.get_track(tid)
            if not track.locked:
                continue
            if tid in primary:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Locked Track cannot participate in ripple trim",
                    entity_id=tid,
                    path=f"timelines.{timeline.id}.tracks.{tid}",
                    details={"reason": "track_locked", "operation": operation},
                )
            if any(
                candidate.timeline_range.start >= threshold
                for candidate in track.items
            ):
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Locked Track cannot shift its clips during ripple trim",
                    entity_id=tid,
                    path=f"timelines.{timeline.id}.tracks.{tid}",
                    details={"reason": "track_locked", "operation": operation},
                )
        return participants

    # ------------------------------------------------------------------ slip / slide

    def slip_clip(self, clip_id: EntityId, delta: Time) -> SlipResult:
        """Shift one MediaClip's source window without moving it in the Program.

        The Clip keeps its Timeline range, duration, Track and link state;
        only the source in/out points move by the exact *delta*.
        """
        self._require_slip_delta(delta)
        _, track, item = self._locate_item(clip_id)
        self._ensure_item_not_linked(item.id)
        self._ensure_track_unlocked_for_slip(track)
        if not isinstance(item, MediaClip):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "slip_clip requires a MediaClip",
                entity_id=item.id,
                details={"reason": "slip_requires_media_clip"},
            )
        slipped = self._slip_media_clip(item, delta)
        self._validate_existing_media_clip(track, slipped)
        self._replace_item(track, item.id, (slipped,))
        return SlipResult(slipped=slipped)

    def slip_linked_av(self, link_id: EntityId, delta: Time) -> SlipLinkedAVResult:
        """Shift both members of a linked A/V pair by one common source delta."""
        self._require_slip_delta(delta)
        located = self._locate_linked_av(link_id)
        self._ensure_track_unlocked_for_slip(located.video_track)
        self._ensure_track_unlocked_for_slip(located.audio_track)
        video = self._slip_media_clip(located.video, delta)
        audio = self._slip_media_clip(located.audio, delta)
        self._validate_existing_media_clip(located.video_track, video)
        self._validate_existing_media_clip(located.audio_track, audio)
        replacements: dict[EntityId, TimelineItem] = {
            video.id: video,
            audio.id: audio,
        }
        affected = {located.video_track.id, located.audio_track.id}
        self._commit_timeline(
            tracks=tuple(
                self._copy_track(
                    track,
                    items=[replacements.get(it.id, it) for it in track.items],
                )
                if track.id in affected
                else track
                for track in self.timeline.tracks
            ),
            av_clip_links=self.timeline.av_clip_links,
        )
        return SlipLinkedAVResult(
            slipped=LinkedAVClips(
                link=located.link,
                video=video,
                audio=audio,
            )
        )

    def slide_clip(self, clip_id: EntityId, delta: Time) -> SlideResult:
        """Move one single Clip in the Program and adjust both adjacent Clips.

        The Clip keeps its own source mapping and duration; the immediately
        adjacent left and right Clips absorb the movement at the shared seams,
        so the total Program duration is unchanged.  A missing neighbour (gap
        or open Program boundary) rejects the whole edit.
        """
        self._require_slide_delta(delta)
        _, _, item = self._locate_item(clip_id)
        self._ensure_item_not_linked(item.id)
        members = self._card_member_positions(clip_id)
        moved, lefts, rights = self._apply_slide(members, delta)
        return SlideResult(
            moved=moved[item.id],
            left=lefts[self._single_side_id(lefts)],
            right=rights[self._single_side_id(rights)],
        )

    def slide_linked_av(
        self,
        link_id: EntityId,
        delta: Time,
    ) -> SlideLinkedAVResult:
        """Move a linked A/V card and adjust every adjacent neighbour card."""
        self._require_slide_delta(delta)
        located = self._locate_linked_av(link_id)
        members = self._card_member_positions(located.video.id)
        moved, lefts, rights = self._apply_slide(members, delta)
        adjusted = tuple([*lefts.values(), *rights.values()])
        updated_video = moved[located.video.id]
        updated_audio = moved[located.audio.id]
        return SlideLinkedAVResult(
            moved=LinkedAVClips(
                link=located.link,
                video=cast(MediaClip, updated_video),
                audio=cast(MediaClip, updated_audio),
            ),
            adjusted=adjusted,
        )

    def _require_slip_delta(self, delta: Time) -> None:
        if not isinstance(delta, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "slip delta must be a Time",
                details={"delta": repr(delta)},
            )

    def _require_slide_delta(self, delta: Time) -> None:
        if not isinstance(delta, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "slide delta must be a Time",
                details={"delta": repr(delta)},
            )

    def _ensure_track_unlocked_for_slip(self, track: Track) -> None:
        if track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Locked Track cannot participate in slip",
                entity_id=track.id,
                path=f"timelines.{self.timeline.id}.tracks.{track.id}",
                details={"reason": "track_locked", "operation": "slip"},
            )

    def _slip_media_clip(self, clip: MediaClip, delta: Time) -> MediaClip:
        source_range = TimeRange(
            start=clip.source_range.start + delta,
            duration=clip.source_range.duration,
        )
        if source_range.start < Time.zero():
            raise CoreError(
                ErrorCode.SOURCE_OUT_OF_BOUNDS,
                "Slip would move the source window before the Stream start",
                entity_id=clip.id,
                path="source_range",
                details={"source_start": repr(source_range.start)},
            )
        return cast(MediaClip, self._copy_item(clip, source_range=source_range))

    def _card_member_positions(
        self,
        clip_id: EntityId,
    ) -> tuple[tuple[Track, TimelineItem, int], ...]:
        """Return every (Track, item, index) member of one visible card."""
        _, track, item = self._locate_item(clip_id)
        link = self.timeline.find_av_clip_link_for_clip(item.id)
        member_ids = (
            (item.id,)
            if link is None
            else (link.video_clip_id, link.audio_clip_id)
        )
        members: list[tuple[Track, TimelineItem, int]] = []
        for member_id in member_ids:
            for candidate_track in self.timeline.tracks:
                for index, candidate in enumerate(candidate_track.items):
                    if candidate.id == member_id:
                        members.append((candidate_track, candidate, index))
                        break
        if len(members) != len(member_ids):
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "A linked card member was not found in the Timeline",
                entity_id=clip_id,
                details={"reason": "card_member_missing"},
            )
        return tuple(members)

    @staticmethod
    def _single_side_id(items: dict[EntityId, TimelineItem]) -> EntityId:
        for item_id in items:
            return item_id
        raise AssertionError("slide neighbour map must not be empty")

    def _apply_slide(
        self,
        members: tuple[tuple[Track, TimelineItem, int], ...],
        delta: Time,
    ) -> tuple[
        dict[EntityId, TimelineItem],
        dict[EntityId, TimelineItem],
        dict[EntityId, TimelineItem],
    ]:
        timeline = self.timeline
        edit_rate = self._read_edit_rate()
        frame_duration = edit_rate.frame_duration

        for track, _, _ in members:
            if track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Locked Track cannot participate in slide",
                    entity_id=track.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                    details={"reason": "track_locked", "operation": "slide"},
                )

        left_neighbours: dict[EntityId, tuple[Track, TimelineItem]] = {}
        right_neighbours: dict[EntityId, tuple[Track, TimelineItem]] = {}
        for track, item, index in members:
            if index == 0:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "slide requires an immediately adjacent left Clip",
                    entity_id=item.id,
                    details={"reason": "slide_requires_adjacent_neighbours"},
                )
            left = track.items[index - 1]
            if left.timeline_range.end != item.timeline_range.start:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "slide requires an immediately adjacent left Clip",
                    entity_id=item.id,
                    details={"reason": "slide_requires_adjacent_neighbours"},
                )
            if index + 1 >= len(track.items):
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "slide requires an immediately adjacent right Clip",
                    entity_id=item.id,
                    details={"reason": "slide_requires_adjacent_neighbours"},
                )
            right = track.items[index + 1]
            if right.timeline_range.start != item.timeline_range.end:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "slide requires an immediately adjacent right Clip",
                    entity_id=item.id,
                    details={"reason": "slide_requires_adjacent_neighbours"},
                )
            left_neighbours[left.id] = (track, left)
            right_neighbours[right.id] = (track, right)

        self._ensure_slide_neighbour_links(left_neighbours)
        self._ensure_slide_neighbour_links(right_neighbours)

        moved: dict[EntityId, TimelineItem] = {}
        for _, item, _ in members:
            moved[item.id] = self._copy_item(
                item,
                timeline_range=TimeRange(
                    start=item.timeline_range.start + delta,
                    duration=item.timeline_range.duration,
                ),
            )

        lefts: dict[EntityId, TimelineItem] = {}
        for neighbour_track, neighbour in left_neighbours.values():
            self._ensure_track_unlocked_for_slide(neighbour_track)
            duration = neighbour.timeline_range.duration + delta
            if duration < frame_duration:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "slide would leave the left neighbour shorter than one frame",
                    entity_id=neighbour.id,
                )
            lefts[neighbour.id] = self._copy_item(
                neighbour,
                source_range=(
                    TimeRange(
                        start=neighbour.source_range.start,
                        duration=duration,
                    )
                    if isinstance(neighbour, MediaClip)
                    else None
                ),
                timeline_range=TimeRange(
                    start=neighbour.timeline_range.start,
                    duration=duration,
                ),
            )

        rights: dict[EntityId, TimelineItem] = {}
        for neighbour_track, neighbour in right_neighbours.values():
            self._ensure_track_unlocked_for_slide(neighbour_track)
            duration = neighbour.timeline_range.duration - delta
            if duration < frame_duration:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "slide would leave the right neighbour shorter than one frame",
                    entity_id=neighbour.id,
                )
            rights[neighbour.id] = self._copy_item(
                neighbour,
                source_range=(
                    TimeRange(
                        start=neighbour.source_range.start + delta,
                        duration=duration,
                    )
                    if isinstance(neighbour, MediaClip)
                    else None
                ),
                timeline_range=TimeRange(
                    start=neighbour.timeline_range.start + delta,
                    duration=duration,
                ),
            )

        replacements: dict[EntityId, TimelineItem] = {
            **moved,
            **lefts,
            **rights,
        }
        for track, item, _ in members:
            self._validate_slide_replacement(track, replacements[item.id])
        for neighbour_track, neighbour in (
            *left_neighbours.values(),
            *right_neighbours.values(),
        ):
            self._validate_slide_replacement(
                neighbour_track,
                replacements[neighbour.id],
            )

        affected = {track.id for track, _, _ in members}
        affected.update(
            track.id
            for track, _ in (*left_neighbours.values(), *right_neighbours.values())
        )
        self._commit_timeline(
            tracks=tuple(
                self._copy_track(
                    track,
                    items=[replacements.get(it.id, it) for it in track.items],
                )
                if track.id in affected
                else track
                for track in timeline.tracks
            ),
            av_clip_links=timeline.av_clip_links,
        )
        return moved, lefts, rights

    def _ensure_track_unlocked_for_slide(self, track: Track) -> None:
        if track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Locked Track cannot participate in slide",
                entity_id=track.id,
                path=f"timelines.{self.timeline.id}.tracks.{track.id}",
                details={"reason": "track_locked", "operation": "slide"},
            )

    def _ensure_slide_neighbour_links(
        self,
        neighbours: dict[EntityId, tuple[Track, TimelineItem]],
    ) -> None:
        """Keep linked A/V neighbour cards fully inside one slide edit."""
        timeline = self.timeline
        for neighbour_id in neighbours:
            link = timeline.find_av_clip_link_for_clip(neighbour_id)
            if link is None:
                continue
            companion_id = (
                link.audio_clip_id
                if neighbour_id == link.video_clip_id
                else link.video_clip_id
            )
            if companion_id not in neighbours:
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "slide cannot trim a single member of a linked A/V neighbour",
                    entity_id=neighbour_id,
                    details={"reason": "slide_neighbour_link_mismatch"},
                )

    def _validate_slide_replacement(
        self,
        track: Track,
        item: TimelineItem,
    ) -> None:
        if isinstance(item, MediaClip):
            self._validate_existing_media_clip(track, item)
        else:
            self._validate_existing_text_clip(track, item)

    # ------------------------------------------------------------------ basic trim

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
        _, left_track, left = self._locate_item(left_id)
        self._ensure_item_not_linked(left.id)
        if left_id == right_id:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "merge_split requires two distinct Clips",
                entity_id=left_id,
            )

        _, right_track, right = self._locate_item(right_id)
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
        updated = self._build_replacement_timeline(
            current=current,
            tracks=tracks,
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
            locked=track.locked,
            sync_locked=track.sync_locked,
            muted=track.muted,
            soloed=track.soloed,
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

    def _locate_linked_av(self, link_id: EntityId) -> _LocatedLinkedAV:
        timeline = self.timeline
        link = timeline.get_av_clip_link(link_id)
        _, video_track, video_item = self._locate_item(link.video_clip_id)
        _, audio_track, audio_item = self._locate_item(link.audio_clip_id)
        if (
            not isinstance(video_item, MediaClip)
            or video_track.kind != TrackKind.VIDEO
        ):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Linked video member must be a MediaClip on a video Track",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                details={
                    "link_id": link.id,
                    "video_clip_id": link.video_clip_id,
                    "track_id": video_track.id,
                },
            )
        if (
            not isinstance(audio_item, MediaClip)
            or audio_track.kind != TrackKind.AUDIO
        ):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Linked audio member must be a MediaClip on an audio Track",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                details={
                    "link_id": link.id,
                    "audio_clip_id": link.audio_clip_id,
                    "track_id": audio_track.id,
                },
            )

        self._project._validate_av_clip_link(timeline, link)
        asset = self._project.get_asset(video_item.asset_id)
        video_stream = asset.get_stream(video_item.stream_id)
        audio_stream = asset.get_stream(audio_item.stream_id)
        if not isinstance(video_stream, VideoStream) or not isinstance(
            audio_stream, AudioStream
        ):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Linked members must reference video and audio streams",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                details={
                    "link_id": link.id,
                    "video_clip_id": video_item.id,
                    "audio_clip_id": audio_item.id,
                },
            )
        self._validate_media_clip(video_track, video_stream, video_item)
        self._validate_media_clip(audio_track, audio_stream, audio_item)
        return _LocatedLinkedAV(
            timeline=timeline,
            link=link,
            video_track=video_track,
            video=video_item,
            video_stream=video_stream,
            audio_track=audio_track,
            audio=audio_item,
            audio_stream=audio_stream,
        )

    def _ensure_linked_track_kind(
        self,
        located: _LocatedLinkedAV,
        track: Track,
        *,
        expected: TrackKind,
        clip_id: EntityId,
    ) -> None:
        if track.kind != expected:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Linked A/V target Track has the wrong role",
                entity_id=clip_id,
                path=f"timelines.{located.timeline.id}.tracks.{track.id}",
                details={
                    **self._linked_details(located),
                    "track_id": track.id,
                    "track_kind": track.kind.value,
                    "expected_track_kind": expected.value,
                },
            )

    def _ensure_linked_source_range_available(
        self,
        located: _LocatedLinkedAV,
        stream: VideoStream | AudioStream,
        source_range: TimeRange,
        *,
        clip_id: EntityId,
    ) -> None:
        if source_range.start < Time.zero():
            raise CoreError(
                ErrorCode.SOURCE_OUT_OF_BOUNDS,
                "Linked edit starts before the Stream source range",
                entity_id=clip_id,
                path="source_range",
                details={
                    **self._linked_details(located),
                    "stream_id": stream.id,
                    "source_start": repr(source_range.start),
                },
            )
        if stream.duration is not None and source_range.end > stream.duration:
            raise CoreError(
                ErrorCode.SOURCE_OUT_OF_BOUNDS,
                "Linked edit exceeds the Stream source duration",
                entity_id=clip_id,
                path="source_range",
                details={
                    **self._linked_details(located),
                    "stream_id": stream.id,
                    "stream_duration": repr(stream.duration),
                },
            )

    def _resolve_linked_split_ids(
        self,
        right_ids: LinkedAVSplitIds | None,
    ) -> LinkedAVSplitIds:
        if right_ids is None:
            video_id = self._new_item_id()
            resolved = LinkedAVSplitIds(
                right_video_clip_id=video_id,
                right_audio_clip_id=self._new_item_id(excluded={video_id}),
                right_link_id=self._new_av_link_id(),
            )
        elif isinstance(right_ids, LinkedAVSplitIds):
            resolved = LinkedAVSplitIds(
                right_video_clip_id=right_ids.right_video_clip_id,
                right_audio_clip_id=right_ids.right_audio_clip_id,
                right_link_id=right_ids.right_link_id,
            )
        else:
            raise CoreError(
                ErrorCode.INVALID_ID,
                "right_ids must be LinkedAVSplitIds or None",
                details={"right_ids_type": type(right_ids).__name__},
            )

        self._ensure_item_id_available(resolved.right_video_clip_id)
        self._ensure_item_id_available(resolved.right_audio_clip_id)
        self._ensure_av_link_id_available(resolved.right_link_id)
        return resolved

    def _candidate_linked_tracks(
        self,
        timeline: Timeline,
        *,
        remove_item_ids: set[EntityId],
        additions: dict[EntityId, tuple[MediaClip, ...]],
    ) -> tuple[Track, ...]:
        tracks: list[Track] = []
        for track in timeline.tracks:
            extra_items = additions.get(track.id, ())
            if extra_items or any(
                item.id in remove_item_ids for item in track.items
            ):
                remaining = [
                    item
                    for item in track.items
                    if item.id not in remove_item_ids
                ]
                remaining.extend(extra_items)
                tracks.append(self._copy_track(track, items=remaining))
            else:
                tracks.append(track)
        return tuple(tracks)

    def _ensure_linked_split_compatible(
        self,
        left: _LocatedLinkedAV,
        right: _LocatedLinkedAV,
    ) -> None:
        if (
            left.video_track.id != right.video_track.id
            or left.audio_track.id != right.audio_track.id
        ):
            self._raise_linked_split_incompatible(
                left,
                right,
                "Linked split merge requires matching member Tracks",
            )
        if left.video.timeline_range.end != right.video.timeline_range.start:
            self._raise_linked_split_incompatible(
                left,
                right,
                "Linked split merge requires consecutive Timeline ranges",
            )
        for left_clip, right_clip in (
            (left.video, right.video),
            (left.audio, right.audio),
        ):
            if (
                left_clip.name != right_clip.name
                or left_clip.asset_id != right_clip.asset_id
                or left_clip.stream_id != right_clip.stream_id
                or left_clip.conform != right_clip.conform
                or left_clip.metadata != right_clip.metadata
            ):
                self._raise_linked_split_incompatible(
                    left,
                    right,
                    "Linked split merge requires compatible member fields",
                )
            if left_clip.source_range.end != right_clip.source_range.start:
                self._raise_linked_split_incompatible(
                    left,
                    right,
                    "Linked split merge requires consecutive source ranges",
                )

        left_asset_range = TimeRange(
            start=(
                left.video_stream.presentation_offset
                + left.video.source_range.start
            ),
            duration=left.video.source_range.duration,
        )
        right_asset_range = TimeRange(
            start=(
                right.video_stream.presentation_offset
                + right.video.source_range.start
            ),
            duration=right.video.source_range.duration,
        )
        if left_asset_range.end != right_asset_range.start:
            self._raise_linked_split_incompatible(
                left,
                right,
                "Linked split merge requires consecutive Asset presentation ranges",
            )

    def _raise_linked_split_incompatible(
        self,
        left: _LocatedLinkedAV,
        right: _LocatedLinkedAV,
        message: str,
    ) -> None:
        raise CoreError(
            ErrorCode.INVALID_AV_LINK,
            message,
            entity_id=left.link.id,
            path=f"timelines.{left.timeline.id}.av_clip_links.{left.link.id}",
            details={
                "left_link_id": left.link.id,
                "right_link_id": right.link.id,
                "left_video_clip_id": left.video.id,
                "left_audio_clip_id": left.audio.id,
                "right_video_clip_id": right.video.id,
                "right_audio_clip_id": right.audio.id,
            },
        )

    def _linked_details(
        self,
        located: _LocatedLinkedAV,
    ) -> dict[str, EntityId]:
        return {
            "link_id": located.link.id,
            "video_clip_id": located.video.id,
            "audio_clip_id": located.audio.id,
        }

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
        _validate_media_clip_for_edit_rate(
            timeline_id=timeline.id,
            edit_rate=self._read_edit_rate(),
            track=track,
            stream=stream,
            clip=clip,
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
                muted=item.muted,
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
            locked=track.locked,
            sync_locked=track.sync_locked,
            muted=track.muted,
            soloed=track.soloed,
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
        _validate_text_clip_for_edit_rate(
            timeline_id=timeline.id,
            edit_rate=self._read_edit_rate(),
            track=track,
            clip=clip,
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


class TimelineEditor(_TimelineEditorAlgorithms):
    """Current public v0.2 Timeline editor."""
