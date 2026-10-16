"""Test-only builders for v0.5 composite Clips in the Qt UI suite.

ADR-0008: a v0.5 Clip is one Track item holding an ordered ``elements`` tuple.
These helpers keep element construction (identity, ``source_range``,
``clip_range``, ``primary_element_id``) in one place so the UI scenarios build
real composite Clips instead of the removed v0.4 single-stream Clip shape.

This module is test support only; it is never imported from ``src``.
"""

from __future__ import annotations

from movix.core import ClipCompositing, Time, TimeRange
from movix.core._clip import (
    AudioElement,
    Clip,
    SubtitleElement,
    VideoElement,
)

__all__ = (
    "audio_clip",
    "audio_element",
    "av_clip",
    "subtitle_clip",
    "video_clip",
    "video_element",
)


def video_element(
    element_id: str,
    asset_id: str,
    stream_id: str,
    *,
    duration: Time,
    source_start: Time = Time.zero(),
) -> VideoElement:
    local = TimeRange(Time.zero(), duration)
    return VideoElement(
        element_id,
        asset_id,
        stream_id,
        TimeRange(source_start, duration),
        local,
    )


def audio_element(
    element_id: str,
    asset_id: str,
    stream_id: str,
    *,
    duration: Time,
    source_start: Time = Time.zero(),
    muted: bool = False,
) -> AudioElement:
    local = TimeRange(Time.zero(), duration)
    return AudioElement(
        element_id,
        asset_id,
        stream_id,
        TimeRange(source_start, duration),
        local,
        muted=muted,
    )


def video_clip(
    clip_id: str,
    asset_id: str,
    stream_id: str,
    *,
    duration: Time,
    timeline_start: Time = Time.zero(),
    source_start: Time = Time.zero(),
    name: str | None = None,
) -> Clip:
    element_id = f"{clip_id}-video"
    return Clip(
        id=clip_id,
        name=name if name is not None else clip_id,
        timeline_range=TimeRange(timeline_start, duration),
        elements=(
            video_element(
                element_id,
                asset_id,
                stream_id,
                duration=duration,
                source_start=source_start,
            ),
        ),
        primary_element_id=element_id,
        compositing=ClipCompositing(),
    )


def audio_clip(
    clip_id: str,
    asset_id: str,
    stream_id: str,
    *,
    duration: Time,
    timeline_start: Time = Time.zero(),
    source_start: Time = Time.zero(),
    name: str | None = None,
    muted: bool = False,
) -> Clip:
    element_id = f"{clip_id}-audio"
    return Clip(
        id=clip_id,
        name=name if name is not None else clip_id,
        timeline_range=TimeRange(timeline_start, duration),
        elements=(
            audio_element(
                element_id,
                asset_id,
                stream_id,
                duration=duration,
                source_start=source_start,
                muted=muted,
            ),
        ),
        primary_element_id=element_id,
    )


def subtitle_clip(
    clip_id: str,
    text: str,
    *,
    duration: Time,
    timeline_start: Time = Time.zero(),
    name: str | None = None,
) -> Clip:
    element_id = f"{clip_id}-subtitle"
    return Clip(
        id=clip_id,
        name=name if name is not None else clip_id,
        timeline_range=TimeRange(timeline_start, duration),
        elements=(
            SubtitleElement(element_id, text, TimeRange(Time.zero(), duration)),
        ),
        primary_element_id=element_id,
    )


def av_clip(
    clip_id: str,
    asset_id: str,
    video_stream_id: str,
    audio_stream_id: str,
    *,
    duration: Time,
    timeline_start: Time = Time.zero(),
    source_start: Time = Time.zero(),
    name: str | None = None,
    mute_audio: bool = False,
) -> Clip:
    video = video_element(
        f"{clip_id}-video",
        asset_id,
        video_stream_id,
        duration=duration,
        source_start=source_start,
    )
    audio = audio_element(
        f"{clip_id}-audio",
        asset_id,
        audio_stream_id,
        duration=duration,
        source_start=source_start,
        muted=mute_audio,
    )
    return Clip(
        id=clip_id,
        name=name if name is not None else clip_id,
        timeline_range=TimeRange(timeline_start, duration),
        elements=(video, audio),
        primary_element_id=video.id,
        compositing=ClipCompositing(),
    )
