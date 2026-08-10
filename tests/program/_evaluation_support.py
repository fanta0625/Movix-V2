from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    SemanticMediaTarget,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.program import ProgramInputCorrelation


def local_target(path: str) -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(MediaPathFlavor.POSIX, path)


def make_project(
    *,
    edit_rate: FrameRate = FrameRate(25, 1),
    canvas: ProgramCanvas = ProgramCanvas(
        1_920,
        1_080,
        Fraction(1, 1),
    ),
    metadata: dict[str, object] | None = None,
) -> Project:
    return Project.create(
        name="Program evaluation",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=edit_rate,
            canvas=canvas,
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
        metadata=metadata,
    )


def add_asset(
    project: Project,
    *,
    asset_id: str,
    semantic_media_target: SemanticMediaTarget | None = None,
    video_id: str | None = None,
    audio_id: str | None = None,
    duration: Time | None = Time.seconds(30),
    video_rate: FrameRate | None = FrameRate(25, 1),
    video_rate_mode: VideoFrameRateMode | None = None,
    video_offset: Time = Time.zero(),
    audio_offset: Time = Time.zero(),
    sample_rate: int | None = 48_000,
    transform: VideoDisplayTransform = VideoDisplayTransform(),
    video_binding: ContainerStreamBinding | None = None,
    audio_binding: ContainerStreamBinding | None = None,
) -> None:
    streams = []
    if video_id is not None:
        streams.append(
            VideoStream(
                id=video_id,
                duration=duration,
                frame_rate=video_rate,
                frame_rate_mode=video_rate_mode,
                presentation_offset=video_offset,
                display_transform=transform,
                binding=video_binding,
            )
        )
    if audio_id is not None:
        streams.append(
            AudioStream(
                id=audio_id,
                duration=duration,
                sample_rate=sample_rate,
                presentation_offset=audio_offset,
                binding=audio_binding,
            )
        )
    project.add_asset(
        asset_id=asset_id,
        name=asset_id,
        semantic_media_target=(
            semantic_media_target
            or local_target(f"/program/media/{asset_id}.mov")
        ),
        streams=tuple(streams),
    )


def add_track(project: Project, track_id: str, kind: TrackKind) -> None:
    project.edit_timeline(project.timeline.id).add_track(
        track_id=track_id,
        name=track_id,
        kind=kind,
    )


def insert_video(
    project: Project,
    *,
    track_id: str,
    asset_id: str,
    stream_id: str,
    clip_id: str,
    at: Time,
    duration: Time,
    source_start: Time = Time.zero(),
    conform: ConformPolicy = ConformPolicy.NONE,
) -> None:
    project.edit_timeline(project.timeline.id).insert_media_clip(
        track_id=track_id,
        asset_id=asset_id,
        stream_id=stream_id,
        at=at,
        source_range=TimeRange(source_start, duration),
        conform=conform,
        clip_id=clip_id,
    )


def insert_audio(
    project: Project,
    *,
    track_id: str,
    asset_id: str,
    stream_id: str,
    clip_id: str,
    at: Time,
    duration: Time,
    source_start: Time = Time.zero(),
) -> None:
    project.edit_timeline(project.timeline.id).insert_media_clip(
        track_id=track_id,
        asset_id=asset_id,
        stream_id=stream_id,
        at=at,
        source_range=TimeRange(source_start, duration),
        clip_id=clip_id,
    )


def insert_linked_av(
    project: Project,
    *,
    video_track_id: str,
    audio_track_id: str,
    asset_id: str,
    video_stream_id: str,
    audio_stream_id: str,
    video_clip_id: str,
    audio_clip_id: str,
    link_id: str,
    at: Time,
    duration: Time,
    source_start: Time = Time.zero(),
    conform: ConformPolicy = ConformPolicy.NONE,
) -> None:
    project.edit_timeline(project.timeline.id).insert_linked_av_clips(
        video_track_id=video_track_id,
        audio_track_id=audio_track_id,
        asset_id=asset_id,
        video_stream_id=video_stream_id,
        audio_stream_id=audio_stream_id,
        at=at,
        asset_source_range=TimeRange(source_start, duration),
        video_clip_id=video_clip_id,
        audio_clip_id=audio_clip_id,
        link_id=link_id,
        video_conform=conform,
    )


def make_correlation(
    project: Project,
    *,
    session_id: str = "session-1",
    project_revision: int = 7,
) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        session_id=session_id,
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=project_revision,
        project_snapshot=create_project_semantic_snapshot(project),
    )


def video_binding(index: int, format_stream_id: int | None) -> ContainerStreamBinding:
    return ContainerStreamBinding(
        container_stream_index=index,
        kind=StreamKind.VIDEO,
        format_stream_id=format_stream_id,
    )


def audio_binding(index: int, format_stream_id: int | None) -> ContainerStreamBinding:
    return ContainerStreamBinding(
        container_stream_index=index,
        kind=StreamKind.AUDIO,
        format_stream_id=format_stream_id,
    )
