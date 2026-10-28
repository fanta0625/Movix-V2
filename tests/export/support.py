from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from typing import TypeVar

from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._clip import AudioElement, Clip, ClipCompositing, VideoElement
from movix.core import Project
from movix.core._project_snapshot import (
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
    *,
    lut_library: object | None = None,
) -> ExportPlan:
    return build_export_plan(
        make_export_program(project, timeline_id),
        preset_id,
        lut_library=lut_library,
    )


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
    media_track = editor.add_track(
        track_id="v1",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    source_range = TimeRange(source_start, duration)
    local_range = TimeRange(Time.zero(), duration)
    conform = (
        ConformPolicy.NONE
        if source_rate is None or source_rate == edit_rate
        else ConformPolicy.NEAREST_FRAME
    )
    elements = [
        VideoElement("video-left-element", asset.id, "video-0", source_range, local_range, conform)
    ]
    if linked:
        elements.append(
            AudioElement(
                "audio-left-element",
                asset.id,
                "audio-0",
                source_range,
                local_range,
                ConformPolicy.NONE,
            )
        )
    editor.insert_clip(
        media_track.id,
        Clip(
            "video-left",
            "video-left",
            TimeRange(Time.zero(), duration),
            tuple(elements),
            primary_element_id="video-left-element",
            compositing=ClipCompositing(),
        ),
    )
    return ExportScenario(
        project=project,
        timeline_id=timeline.id,
        video_track_id=media_track.id,
        audio_track_id=media_track.id,
    )


_T = TypeVar("_T")


def run_on_export_worker_thread(work: Callable[[], _T]) -> _T:
    """Run `work` on the worker thread the product exports on.

    `ExportCoordinator` submits every real PyAV job to its own
    `ThreadPoolExecutor`, so the backend never runs on the thread that owns the
    GUI.  A fresh thread also starts without a COM apartment, which the explicit
    Media Foundation provider (`ffmpeg.h264_mf`) needs: the Media Foundation
    transform it creates requires a multithreaded apartment, and
    `avcodec_open2` fails with `EINVAL` when the calling thread is already a
    single-threaded apartment.  Qt Multimedia audio turns the thread that starts
    it into an STA for the rest of the process, so a suite that ran real Qt
    audio earlier leaves the pytest main thread unable to open this provider.  A
    backend test that must prove the provider's output contract therefore uses
    the same thread boundary as the product instead of inheriting the main
    thread's apartment.
    """

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(work).result()


def insert_linked_av_composite(
    editor,
    project,
    *,
    track_id: str,
    clip_id: str,
    asset_id: str,
    video_stream_id: str,
    audio_stream_id: str,
    at: Time,
    source_range: TimeRange,
    video_conform: ConformPolicy = ConformPolicy.NONE,
):
    """Insert one composite Clip carrying a Video and an Audio Element."""

    from movix.core._clip import AudioElement, Clip, ClipCompositing, VideoElement

    local_range = TimeRange(Time.zero(), source_range.duration)
    video = VideoElement(
        f"{clip_id}-element-v",
        asset_id,
        video_stream_id,
        source_range,
        local_range,
        video_conform,
    )
    audio = AudioElement(
        f"{clip_id}-element-a",
        asset_id,
        audio_stream_id,
        source_range,
        local_range,
        ConformPolicy.NONE,
    )
    return editor.insert_clip(
        track_id,
        Clip(
            clip_id,
            clip_id,
            TimeRange(at, source_range.duration),
            (video, audio),
            primary_element_id=video.id,
            compositing=ClipCompositing(),
        ),
    )
