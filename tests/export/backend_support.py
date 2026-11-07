from __future__ import annotations

from pathlib import Path
from fractions import Fraction

from movix.core import (
    AudioStream,
    ClipEffect,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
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
from movix.export import (
    ExportBackendRequest,
    EncoderProfileFamily,
    ExportPresetId,
    LIBX264_REFERENCE_V1,
    STANDARD_H264_SDR_V1,
    observe_local_file,
    resolve_encoding_spec,
)
from tests.core.support import local_media_target
from tests.export.support import build_test_export_plan


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def make_backend_project(
    *,
    media_name: str = "export_bt709_multistream.mp4",
    edit_rate: FrameRate = FrameRate(25),
    source_rate: FrameRate | None = FrameRate(25),
    source_mode: VideoFrameRateMode | None = None,
    video_index: int = 0,
    video_format_id: int = 1,
    audio_index: int | None = 2,
    audio_format_id: int = 3,
    audio_rate: int = 44_100,
    duration: Time = Time.seconds(1),
    source_start: Time = Time.zero(),
    transform: VideoDisplayTransform = VideoDisplayTransform(),
    canvas: ProgramCanvas = ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    bound: bool = True,
    compositing: ClipCompositing | None = None,
    effects: tuple[ClipEffect, ...] = (),
    speed: Fraction = Fraction(1),
    lut: object | None = None,
    validation: object | None = None,
 ) -> tuple[Project, str]:
    project = Project.create(
        name="Backend",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            canvas,
        ),
        project_id="backend-project",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
    )
    streams = [
        VideoStream(
            id="video-selected",
            duration=Time.seconds(4),
            frame_rate=source_rate,
            frame_rate_mode=source_mode,
            display_transform=transform,
            binding=(
                ContainerStreamBinding(video_index, StreamKind.VIDEO, video_format_id)
                if bound
                else None
            ),
        )
    ]
    if audio_index is not None:
        streams.append(
            AudioStream(
                id="audio-selected",
                duration=Time.seconds(4),
                sample_rate=audio_rate,
                binding=(
                    ContainerStreamBinding(
                        audio_index,
                        StreamKind.AUDIO,
                        audio_format_id,
                    )
                    if bound
                    else None
                ),
            )
        )
    asset = project.add_asset(
        asset_id="asset-selected",
        name="Fixture",
        semantic_media_target=local_media_target(
            str((MEDIA_ROOT / media_name).resolve())
        ),
        streams=tuple(streams),
        validation=validation,
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    media_track = editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    conform = (
        ConformPolicy.NONE
        if source_rate is None or source_rate == edit_rate
        else ConformPolicy.NEAREST_FRAME
    )
    source_range = TimeRange(source_start, duration)
    local_range = TimeRange(Time.zero(), duration)
    elements = [
        VideoElement(
            "video-left-element",
            asset.id,
            "video-selected",
            source_range,
            local_range,
            conform,
        )
    ]
    if audio_index is not None:
        elements.append(
            AudioElement(
                "audio-left-element",
                asset.id,
                "audio-selected",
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
            compositing=(
                ClipCompositing() if compositing is None else compositing
            ),
            effects=effects,
            lut=lut,
        ),
    )
    if speed != 1:
        # The Clip's program duration follows the retained source window; the
        # source window itself is never rewritten.
        project.edit_timeline(timeline.id).set_clip_speed("video-left", speed)
    return project, timeline.id


def make_backend_request(
    project: Project,
    timeline_id: str,
    target: Path,
    *,
    preset_id: ExportPresetId = ExportPresetId.LANDSCAPE_1080P_V0_1,
    job_id: str = "job-test",
    profile_family: EncoderProfileFamily = STANDARD_H264_SDR_V1,
    lut_library: object | None = None,
) -> ExportBackendRequest:
    plan = build_test_export_plan(
        project, timeline_id, preset_id, lut_library=lut_library
    )
    spec = resolve_encoding_spec(
        plan,
        profile_family,
        LIBX264_REFERENCE_V1,
    )
    return ExportBackendRequest(
        job_id=job_id,
        plan=plan,
        spec=spec,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )


__all__ = ["MEDIA_ROOT", "make_backend_project", "make_backend_request"]
