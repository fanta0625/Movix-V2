from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from typing import Iterator
from typing import Any
from unittest import TestCase

from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
    FrameRate,
    LinkedAVClips,
    ProgramCanvas,
    ProgramSettings,
    ProjectMigrationIntent,
    ProjectMigrationMode,
    Project,
    StreamKind,
    Time,
    TimeRange,
    Timeline,
    TimelineEditor,
    Track,
    TrackKind,
    VideoStream,
    migrate_legacy_project,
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


@dataclass(frozen=True, slots=True)
class LinkedAVScenario:
    project: Project
    asset: Asset
    timeline: Timeline
    editor: TimelineEditor
    video_track: Track
    audio_track: Track
    pair: LinkedAVClips


def make_empty_project(
    *,
    name: str,
    project_id: str,
    edit_rate: FrameRate = FrameRate(25, 1),
) -> Project:
    return Project.create(
        name=name,
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id=project_id,
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )


def migrate_vector_project(document: dict[str, Any]) -> Project:
    """Explicitly migrate one historical single-graph test vector to v0.3."""
    timelines = document["timelines"]
    if len(timelines) != 1:
        raise ValueError("vector helper requires exactly one explicit Timeline")
    timeline = timelines[0]
    rate = timeline["edit_rate"]
    return migrate_legacy_project(
        document,
        intent=ProjectMigrationIntent(
            mode=ProjectMigrationMode.USE_EXISTING_GRAPH,
            sequence_id="sequence-vector",
            sequence_name="Program",
            timeline_id=timeline["id"],
            timeline_name=None,
            program_settings=ProgramSettings(
                FrameRate(rate["numerator"], rate["denominator"]),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
        ),
    ).project


def make_scenario(
    *,
    source_rate: FrameRate | None = FrameRate(25, 1),
    edit_rate: FrameRate = FrameRate(25, 1),
) -> Scenario:
    project = Project.create(
        name="Contract project",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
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
    timeline = project.timeline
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


def make_linked_av_scenario(
    *,
    edit_rate: FrameRate = FrameRate(25, 1),
    source_rate: FrameRate | None = FrameRate(25, 1),
    video_bound: bool = False,
    audio_bound: bool = False,
    video_presentation_offset: Time = Time.seconds(1),
    audio_presentation_offset: Time = Time.zero(),
    asset_start: Time = Time.seconds(2),
    duration: Time = Time.seconds(4),
    video_duration: Time = Time.seconds(20),
    audio_duration: Time = Time.seconds(20),
) -> LinkedAVScenario:
    project = Project.create(
        name="Linked contract",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-linked",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = project.add_asset(
        asset_id="asset-1",
        name="Linked camera",
        uri="media/camera-av.mp4",
        streams=(
            VideoStream(
                id="video-0",
                duration=video_duration,
                frame_rate=source_rate,
                presentation_offset=video_presentation_offset,
                binding=(
                    ContainerStreamBinding(2, StreamKind.VIDEO, 101)
                    if video_bound
                    else None
                ),
            ),
            AudioStream(
                id="audio-0",
                duration=audio_duration,
                sample_rate=48_000,
                presentation_offset=audio_presentation_offset,
                binding=(
                    ContainerStreamBinding(5, StreamKind.AUDIO, 102)
                    if audio_bound
                    else None
                ),
            ),
        ),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.VIDEO,
    )
    audio_track = editor.add_track(
        track_id="track-a1",
        name="A1",
        kind=TrackKind.AUDIO,
    )
    pair = editor.insert_linked_av_clips(
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id=asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(asset_start, duration),
        video_clip_id="clip-video-left",
        audio_clip_id="clip-audio-left",
        link_id="link-left",
        video_name="Camera",
        audio_name="Camera audio",
        video_metadata={"movix.test": {"take": 1}},
        audio_metadata={"movix.test": {"channels": [1, 2]}},
    )
    return LinkedAVScenario(
        project=project,
        asset=asset,
        timeline=timeline,
        editor=editor,
        video_track=video_track,
        audio_track=audio_track,
        pair=pair,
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
