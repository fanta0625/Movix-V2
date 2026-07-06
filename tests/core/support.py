from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator
from unittest import TestCase

from movix.core import (
    Asset,
    AudioStream,
    CoreError,
    ErrorCode,
    FrameRate,
    Project,
    Time,
    Timeline,
    TimelineEditor,
    Track,
    TrackKind,
    VideoStream,
)


@dataclass(frozen=True, slots=True)
class Scenario:
    project: Project
    asset: Asset
    timeline: Timeline
    editor: TimelineEditor
    video_track: Track
    audio_track: Track
    subtitle_track: Track


def make_scenario(
    *,
    source_rate: FrameRate | None = FrameRate(25, 1),
    edit_rate: FrameRate = FrameRate(25, 1),
) -> Scenario:
    project = Project.create(name="Contract project", project_id="project-1")
    asset = project.add_asset(
        asset_id="asset-1",
        name="Camera A",
        uri="media/camera-a.mp4",
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=source_rate,
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
            ),
        ),
    )
    timeline = project.create_timeline(
        timeline_id="timeline-1",
        name="Main",
        edit_rate=edit_rate,
    )
    project.set_main_timeline(timeline.id)
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1", name="V1", kind=TrackKind.VIDEO
    )
    audio_track = editor.add_track(
        track_id="track-a1", name="A1", kind=TrackKind.AUDIO
    )
    subtitle_track = editor.add_track(
        track_id="track-s1", name="S1", kind=TrackKind.SUBTITLE
    )
    return Scenario(
        project=project,
        asset=asset,
        timeline=timeline,
        editor=editor,
        video_track=video_track,
        audio_track=audio_track,
        subtitle_track=subtitle_track,
    )


@contextmanager
def expect_core_error(
    test_case: TestCase, expected_code: ErrorCode
) -> Iterator[None]:
    with test_case.assertRaises(CoreError) as raised:
        yield
    test_case.assertEqual(raised.exception.code, expected_code)


def item_state(editor: TimelineEditor, track_id: str) -> tuple[object, ...]:
    track = editor.timeline.get_track(track_id)
    return tuple(
        (item.id, getattr(item, "source_range", None), item.timeline_range)
        for item in track.items
    )
