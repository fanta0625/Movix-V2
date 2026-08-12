from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from os import name as os_name
from pathlib import Path
from typing import Iterator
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
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    Timeline,
    TimelineEditor,
    Track,
    TrackKind,
    VideoStream,
    target_project_from_v04_bytes,
    target_project_to_v04_bytes,
)
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor


def local_media_target(path: str) -> LocalSemanticMediaTarget:
    normalized = path.replace("\\", "/")
    if len(normalized) >= 3 and normalized[1:3] == ":/":
        return LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, normalized)
    if not normalized.startswith("/"):
        normalized = (
            f"/project/{normalized}"
            if normalized.startswith("media/")
            else f"/project/media/{normalized}"
        )
    return LocalSemanticMediaTarget(MediaPathFlavor.POSIX, normalized)


def project_document_context(path: Path) -> ProjectDocumentContext:
    normalized = str(path.resolve()).replace("\\", "/")
    flavor = MediaPathFlavor.WINDOWS if os_name == "nt" else MediaPathFlavor.POSIX
    return ProjectDocumentContext(flavor, normalized)


def save_project_v04(project: Project, path: Path) -> None:
    context = project_document_context(path)
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))


def load_project_v04(path: Path) -> Project:
    return target_project_from_v04_bytes(
        path.read_bytes(),
        source_context=project_document_context(path),
    )


def round_trip_project_v04(project: Project) -> Project:
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    return target_project_from_v04_bytes(
        target_project_to_v04_bytes(project, target_context=context),
        source_context=context,
    )


def load_vector_project_v04(document: dict[str, object]) -> Project:
    return Project.from_dict(
        document,
        source_context=ProjectDocumentContext(
            MediaPathFlavor.POSIX,
            "/project/Edit.mov",
        ),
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
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera-a.mp4",
        ),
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
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera-av.mp4",
        ),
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
