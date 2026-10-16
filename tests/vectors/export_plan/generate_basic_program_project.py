"""Rebuild the embedded basic ExportPlan Project with the v0.6 writer."""

from __future__ import annotations

import argparse
import json
from fractions import Fraction
from pathlib import Path

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import AudioElement, Clip, ClipCompositing, VideoElement
from movix.core import Project


DEFAULT_VECTOR_PATH = Path(__file__).with_name("v0_1") / "basic_program.json"
_DOCUMENT_CONTEXT = ProjectDocumentContext(
    MediaPathFlavor.POSIX,
    "/project/Edit.mov",
)


def build_project() -> Project:
    project = Project.create(
        name="Export vector",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="export-vector-project",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
    )
    project.add_asset(
        asset_id="asset-av",
        name="A/V source",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/vector-av.mp4",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                binding=ContainerStreamBinding(3, StreamKind.VIDEO, 30),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                sample_rate=44_100,
                binding=ContainerStreamBinding(6, StreamKind.AUDIO, 60),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    video = editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    source_range = TimeRange(Time(1, 2), Time.seconds(1))
    local_range = TimeRange(Time.zero(), Time.seconds(1))
    video_element = VideoElement(
        "video-a-element", "asset-av", "video-0", source_range, local_range
    )
    audio_element = AudioElement(
        "audio-a-element", "asset-av", "audio-0", source_range, local_range
    )
    editor.insert_clip(
        video.id,
        Clip(
            "video-a",
            "Video",
            TimeRange(Time.seconds(1), Time.seconds(1)),
            (video_element, audio_element),
            primary_element_id="video-a-element",
            compositing=ClipCompositing(),
        ),
    )
    return project


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vector", type=Path, default=DEFAULT_VECTOR_PATH)
    args = parser.parse_args()
    document = json.loads(args.vector.read_text(encoding="utf-8"))
    document["project"] = build_project().to_dict(target_context=_DOCUMENT_CONTEXT)
    args.vector.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
