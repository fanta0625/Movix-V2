from __future__ import annotations

import argparse
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from movix.compiler import SIMPLE_PLAN_SCHEMA, compile_simple_plan
from movix.core import (
    FrameRate,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    create_project_semantic_snapshot,
)

DEFAULT_OUTPUT = ROOT / "examples" / "out" / "demo.movix"


def build_demo_plan() -> dict[str, object]:
    return {
        "schema": SIMPLE_PLAN_SCHEMA,
        "project": {
            "id": "project-demo",
            "name": "Movix v2 demo",
            "metadata": {
                "movix.ai": {
                    "prompt": "Create a short product intro timeline.",
                }
            },
        },
        "assets": [
            {
                "id": "asset-camera-a",
                "name": "Camera A",
                "uri": "media/camera-a.mp4",
                "streams": [
                    {
                        "id": "video-0",
                        "kind": "video",
                        "duration": "20",
                        "frame_rate": {
                            "numerator": 25,
                            "denominator": 1,
                        },
                    },
                    {
                        "id": "audio-0",
                        "kind": "audio",
                        "duration": "20",
                        "sample_rate": 48_000,
                    },
                ],
            }
        ],
        "timeline": {
            "id": "timeline-main",
            "name": "Main",
            "edit_rate": {
                "numerator": 25,
                "denominator": 1,
            },
            "tracks": [
                {
                    "id": "track-v1",
                    "name": "V1",
                    "kind": "video",
                },
                {
                    "id": "track-a1",
                    "name": "A1",
                    "kind": "audio",
                },
                {
                    "id": "track-s1",
                    "name": "S1",
                    "kind": "subtitle",
                },
            ],
            "items": [
                {
                    "id": "clip-v1-001",
                    "type": "media",
                    "name": "Hero shot",
                    "track_id": "track-v1",
                    "asset_id": "asset-camera-a",
                    "stream_id": "video-0",
                    "source_start": "5",
                    "timeline_start": "0",
                    "duration": "4",
                    "conform": "none",
                    "metadata": {
                        "movix.ai": {
                            "plan_item_id": "scene-01",
                            "role": "opening",
                        }
                    },
                },
                {
                    "id": "clip-a1-001",
                    "type": "media",
                    "name": "Camera audio",
                    "track_id": "track-a1",
                    "asset_id": "asset-camera-a",
                    "stream_id": "audio-0",
                    "source_start": "5",
                    "timeline_start": "0",
                    "duration": "4",
                },
                {
                    "id": "subtitle-001",
                    "type": "text",
                    "name": "Opening subtitle",
                    "track_id": "track-s1",
                    "text": "Movix v2",
                    "timeline_start": "1",
                    "duration": "2",
                },
                {
                    "id": "clip-v1-002",
                    "type": "media",
                    "name": "Return shot",
                    "track_id": "track-v1",
                    "asset_id": "asset-camera-a",
                    "stream_id": "video-0",
                    "source_start": "10",
                    "timeline_start": "6",
                    "duration": "2",
                    "conform": "none",
                },
            ],
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compile a Simple Plan JSON dict into a Movix Project JSON file.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output Project JSON path. Defaults to {DEFAULT_OUTPUT}.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_path = args.output.resolve()

    project = compile_simple_plan(
        build_demo_plan(),
        sequence_id="sequence-main",
        sequence_name="Program",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_document_context=ProjectDocumentContext(
            MediaPathFlavor.WINDOWS if output_path.drive else MediaPathFlavor.POSIX,
            output_path.as_posix(),
        ),
    )
    project.validate()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    project.save_json(output_path)

    loaded = Project.load_json(output_path)
    loaded.validate()
    if create_project_semantic_snapshot(loaded) != create_project_semantic_snapshot(
        project
    ):
        raise RuntimeError("Loaded project does not match the compiled project")

    timeline = loaded.timeline
    item_count = sum(len(track.items) for track in timeline.tracks)
    print(f"compiled project: {loaded.id}")
    print(f"main timeline: {timeline.id}")
    print(f"tracks: {len(timeline.tracks)}")
    print(f"items: {item_count}")
    print(f"saved project json: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
