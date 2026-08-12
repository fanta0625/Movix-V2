from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    Project,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from movix.export.models import ExportPlan, ExportPresetId
from movix.export.planning import build_export_plan


@dataclass(frozen=True, slots=True)
class ExportScenario:
    project: Project
    timeline_id: str
    video_track_id: str
    audio_track_id: str


def make_export_program(
    project: Project,
    timeline_id: str,
    *,
    project_revision: int = 0,
) -> ProgramEvaluationSuccess:
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "session-export-test",
            project.id,
            project.sequence.id,
            timeline_id,
            project_revision,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def build_test_export_plan(
    project: Project,
    timeline_id: str,
    preset_id: ExportPresetId,
) -> ExportPlan:
    return build_export_plan(make_export_program(project, timeline_id), preset_id)


def make_export_scenario(
    *,
    edit_rate: FrameRate = FrameRate(25),
    source_rate: FrameRate | None = FrameRate(25),
    source_rate_mode: VideoFrameRateMode | None = None,
    sample_rate: int | None = 48_000,
    duration: Time = Time.seconds(2),
    source_start: Time = Time.zero(),
    linked: bool = True,
    bound: bool = True,
    display_transform: VideoDisplayTransform = VideoDisplayTransform(),
) -> ExportScenario:
    project = Project.create(
        name="Export",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-export",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
    )
    streams = [
        VideoStream(
            id="video-0",
            duration=Time.seconds(20),
            frame_rate=source_rate,
            frame_rate_mode=source_rate_mode,
            display_transform=display_transform,
            binding=(
                ContainerStreamBinding(4, StreamKind.VIDEO, 40)
                if bound
                else None
            ),
        )
    ]
    if linked:
        streams.append(
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=sample_rate,
                binding=(
                    ContainerStreamBinding(7, StreamKind.AUDIO, 70)
                    if bound
                    else None
                ),
            )
        )
    asset = project.add_asset(
        asset_id="asset-0",
        name="Source",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            "C:/projects/movix/media/source.mp4",
        ),
        streams=tuple(streams),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="v1",
        name="V1",
        kind=TrackKind.VIDEO,
    )
    audio_track = editor.add_track(
        track_id="a1",
        name="A1",
        kind=TrackKind.AUDIO,
    )
    if linked:
        editor.insert_linked_av_clips(
            video_track_id=video_track.id,
            audio_track_id=audio_track.id,
            asset_id=asset.id,
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.zero(),
            asset_source_range=TimeRange(source_start, duration),
            video_clip_id="video-left",
            audio_clip_id="audio-left",
            link_id="link-left",
            video_conform=(
                ConformPolicy.NONE
                if source_rate is None or source_rate == edit_rate
                else ConformPolicy.NEAREST_FRAME
            ),
        )
    else:
        editor.insert_media_clip(
            track_id=video_track.id,
            asset_id=asset.id,
            stream_id="video-0",
            at=Time.zero(),
            source_range=TimeRange(source_start, duration),
            clip_id="video-left",
        )
    return ExportScenario(
        project=project,
        timeline_id=timeline.id,
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
    )
