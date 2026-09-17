from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import (
    EntityId,
    FrameRate,
    MediaClip,
    TextClip,
    Time,
    Timeline,
    TrackKind,
)


class ClipKind(str, Enum):
    MEDIA = "media"
    TEXT = "text"


@dataclass(frozen=True, slots=True)
class TrackView:
    id: EntityId
    name: str
    kind: TrackKind
    index: int
    y: Fraction
    height: int
    locked: bool
    sync_locked: bool
    muted: bool = False
    soloed: bool = False


@dataclass(frozen=True, slots=True)
class ClipView:
    id: EntityId
    track_id: EntityId
    track_index: int
    track_kind: TrackKind
    kind: ClipKind
    label: str
    start: Time
    duration: Time
    x: Fraction
    y: Fraction
    width: Fraction
    height: int
    color: str
    av_link_id: EntityId | None
    linked_partner_clip_id: EntityId | None
    is_linked: bool
    muted: bool = False
    # Exact source mapping copied from the Core MediaClip so pure projection
    # code can align derived resources without re-reading Core objects. None
    # for text clips.
    asset_id: EntityId | None = None
    stream_id: EntityId | None = None
    source_start: Time | None = None
    source_duration: Time | None = None


@dataclass(frozen=True, slots=True)
class TimeTick:
    time: Time
    x: Fraction
    label: str
    is_major: bool = True


@dataclass(frozen=True, slots=True)
class TimelineViewModel:
    timeline_id: EntityId
    timeline_name: str
    edit_rate: FrameRate
    duration: Time
    tracks: tuple[TrackView, ...]
    clips: tuple[ClipView, ...]
    ticks: tuple[TimeTick, ...]
    pixels_per_second: int
    track_height: int
    track_gap: int
    ruler_height: int
    content_width: Fraction
    content_height: Fraction
    main_video_track_id: EntityId | None = None

    @classmethod
    def from_timeline(
        cls,
        timeline: Timeline,
        *,
        edit_rate: FrameRate,
        pixels_per_second: int = 100,
        track_height: int = 64,
        track_gap: int = 4,
        ruler_height: int = 32,
        tick_interval: Time = Time.seconds(1),
        main_video_track_id: EntityId | None = None,
    ) -> TimelineViewModel:
        if not isinstance(timeline, Timeline):
            raise TypeError("timeline must be a Timeline")
        if not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        resolved_pixels_per_second = _positive_int(
            pixels_per_second, "pixels_per_second"
        )
        resolved_track_height = _positive_int(track_height, "track_height")
        resolved_track_gap = _non_negative_int(track_gap, "track_gap")
        resolved_ruler_height = _non_negative_int(ruler_height, "ruler_height")
        resolved_tick_interval = _positive_time(tick_interval, "tick_interval")

        tracks: list[TrackView] = []
        clips: list[ClipView] = []
        linked_members: dict[EntityId, tuple[EntityId, EntityId]] = {}
        for link in timeline.av_clip_links:
            linked_members[link.video_clip_id] = (link.id, link.audio_clip_id)
            linked_members[link.audio_clip_id] = (link.id, link.video_clip_id)
        for track_index, track in enumerate(timeline.tracks):
            track_y = _track_y(
                track_index,
                track_height=resolved_track_height,
                track_gap=resolved_track_gap,
                ruler_height=resolved_ruler_height,
            )
            tracks.append(
                TrackView(
                    id=track.id,
                    name=track.name,
                    kind=track.kind,
                    index=track_index,
                    y=track_y,
                    height=resolved_track_height,
                    locked=track.locked,
                    sync_locked=track.sync_locked,
                    muted=track.muted,
                    soloed=track.soloed,
                )
            )
            for item in track.items:
                linked = linked_members.get(item.id)
                clips.append(
                    ClipView(
                        id=item.id,
                        track_id=track.id,
                        track_index=track_index,
                        track_kind=track.kind,
                        kind=_clip_kind(item),
                        label=_clip_label(item),
                        start=item.timeline_range.start,
                        duration=item.timeline_range.duration,
                        x=_time_to_pixels(
                            item.timeline_range.start,
                            resolved_pixels_per_second,
                        ),
                        y=track_y,
                        width=_time_to_pixels(
                            item.timeline_range.duration,
                            resolved_pixels_per_second,
                        ),
                        height=resolved_track_height,
                        color=_clip_color(item, track.kind),
                        av_link_id=None if linked is None else linked[0],
                        linked_partner_clip_id=(
                            None if linked is None else linked[1]
                        ),
                        is_linked=linked is not None,
                        muted=isinstance(item, MediaClip) and item.muted,
                        asset_id=(
                            item.asset_id
                            if isinstance(item, MediaClip)
                            else None
                        ),
                        stream_id=(
                            item.stream_id
                            if isinstance(item, MediaClip)
                            else None
                        ),
                        source_start=(
                            item.source_range.start
                            if isinstance(item, MediaClip)
                            else None
                        ),
                        source_duration=(
                            item.source_range.duration
                            if isinstance(item, MediaClip)
                            else None
                        ),
                    )
                )

        duration = timeline.duration
        return cls(
            timeline_id=timeline.id,
            timeline_name=timeline.name,
            edit_rate=edit_rate,
            duration=duration,
            tracks=tuple(tracks),
            clips=tuple(clips),
            ticks=_build_ticks(
                duration=duration,
                tick_interval=resolved_tick_interval,
                pixels_per_second=resolved_pixels_per_second,
            ),
            pixels_per_second=resolved_pixels_per_second,
            track_height=resolved_track_height,
            track_gap=resolved_track_gap,
            ruler_height=resolved_ruler_height,
            content_width=_time_to_pixels(duration, resolved_pixels_per_second),
            content_height=_content_height(
                track_count=len(tracks),
                track_height=resolved_track_height,
                track_gap=resolved_track_gap,
                ruler_height=resolved_ruler_height,
            ),
            main_video_track_id=main_video_track_id,
        )


def _positive_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _non_negative_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _positive_time(value: Time, name: str) -> Time:
    if not isinstance(value, Time) or value.to_fraction() <= 0:
        raise ValueError(f"{name} must be a positive Time")
    return value


def _track_y(
    track_index: int,
    *,
    track_height: int,
    track_gap: int,
    ruler_height: int,
) -> Fraction:
    return Fraction(ruler_height + track_index * (track_height + track_gap), 1)


def _content_height(
    *,
    track_count: int,
    track_height: int,
    track_gap: int,
    ruler_height: int,
) -> Fraction:
    if track_count == 0:
        return Fraction(ruler_height, 1)
    return Fraction(
        ruler_height + track_count * track_height + (track_count - 1) * track_gap,
        1,
    )


def _time_to_pixels(time: Time, pixels_per_second: int) -> Fraction:
    return time.to_fraction() * pixels_per_second


def _clip_kind(item: MediaClip | TextClip) -> ClipKind:
    if isinstance(item, MediaClip):
        return ClipKind.MEDIA
    return ClipKind.TEXT


def _clip_label(item: MediaClip | TextClip) -> str:
    if item.name.strip():
        return item.name
    if isinstance(item, TextClip) and item.text.strip():
        return item.text
    return item.id


def _clip_color(item: MediaClip | TextClip, track_kind: TrackKind) -> str:
    if isinstance(item, TextClip):
        return "#f59e0b"
    if track_kind == TrackKind.AUDIO:
        return "#10b981"
    return "#3b82f6"


def _build_ticks(
    *,
    duration: Time,
    tick_interval: Time,
    pixels_per_second: int,
) -> tuple[TimeTick, ...]:
    ticks: list[TimeTick] = []
    current = Time.zero()
    while current <= duration:
        ticks.append(
            TimeTick(
                time=current,
                x=_time_to_pixels(current, pixels_per_second),
                label=_format_time_label(current),
            )
        )
        current = current + tick_interval
    return tuple(ticks)


def _format_time_label(time: Time) -> str:
    seconds = time.to_fraction()
    if seconds.denominator == 1:
        return f"{seconds.numerator}s"
    return f"{seconds.numerator}/{seconds.denominator}s"


__all__ = [
    "ClipKind",
    "ClipView",
    "TimeTick",
    "TimelineViewModel",
    "TrackView",
]
