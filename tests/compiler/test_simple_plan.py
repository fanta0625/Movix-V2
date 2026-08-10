from __future__ import annotations

from copy import deepcopy
from unittest import TestCase
from fractions import Fraction

from movix.compiler import SIMPLE_PLAN_SCHEMA, compile_simple_plan
from movix.core import (
    ErrorCode,
    FrameRate,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    Time,
    VideoFrameRateMode,
)

from tests.core.support import expect_core_error


class SimplePlanCompilerContractTests(TestCase):
    def test_valid_plan_compiles_to_project(self) -> None:
        project = _compile(make_plan())

        project.validate()
        self.assertEqual(project.id, "project-demo")
        self.assertEqual(project.sequence.timeline_id, "timeline-main")

        timeline = project.get_timeline("timeline-main")
        self.assertEqual(timeline.duration, Time.seconds(4))
        self.assertEqual([track.id for track in timeline.tracks], [
            "track-v1",
            "track-a1",
            "track-s1",
        ])
        self.assertEqual(timeline.get_item("clip-v1-001").id, "clip-v1-001")
        self.assertEqual(timeline.get_item("clip-a1-001").id, "clip-a1-001")
        self.assertEqual(timeline.get_item("subtitle-001").id, "subtitle-001")
        asset = project.get_asset("asset-camera-a")
        self.assertEqual(
            asset.semantic_media_target.normalized_absolute_path,
            "/project/media/camera-a.mp4",
        )
        self.assertIsNone(asset.expected_media_baseline)
        self.assertFalse(hasattr(asset, "uri"))
        video_stream = project.get_asset("asset-camera-a").get_stream("video-0")
        self.assertIsNone(video_stream.binding)  # type: ignore[union-attr]
        self.assertEqual(video_stream.presentation_offset, Time.zero())  # type: ignore[union-attr]
        self.assertIs(
            video_stream.frame_rate_mode,  # type: ignore[union-attr]
            VideoFrameRateMode.CONSTANT,
        )
        self.assertEqual(timeline.av_clip_links, ())

    def test_rejects_json_float_time_values(self) -> None:
        plan = make_plan()
        plan["timeline"]["items"][0]["duration"] = 2.5

        with expect_core_error(self, ErrorCode.INVALID_TIME):
            _compile(plan)

    def test_rejects_unknown_schema(self) -> None:
        plan = make_plan()
        plan["schema"] = "movix.plan.v9"

        with expect_core_error(self, ErrorCode.UNSUPPORTED_OPERATION):
            _compile(plan)

    def test_rejects_missing_schema(self) -> None:
        plan = make_plan()
        del plan["schema"]

        with expect_core_error(self, ErrorCode.INVALID_PROJECT):
            _compile(plan)

    def test_rejects_missing_track_reference(self) -> None:
        plan = make_plan()
        plan["timeline"]["items"][0]["track_id"] = "missing-track"

        with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
            _compile(plan)

    def test_rejects_missing_asset_reference(self) -> None:
        plan = make_plan()
        plan["timeline"]["items"][0]["asset_id"] = "missing-asset"

        with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
            _compile(plan)

    def test_rejects_missing_stream_reference(self) -> None:
        plan = make_plan()
        plan["timeline"]["items"][0]["stream_id"] = "missing-stream"

        with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
            _compile(plan)

    def test_rejects_track_type_mismatch(self) -> None:
        plan = make_plan()
        plan["timeline"]["items"][0]["track_id"] = "track-a1"

        with expect_core_error(self, ErrorCode.TRACK_TYPE_MISMATCH):
            _compile(plan)

    def test_rejects_same_track_overlap(self) -> None:
        plan = make_plan()
        plan["timeline"]["items"].append(
            {
                "id": "clip-v1-overlap",
                "type": "media",
                "track_id": "track-v1",
                "asset_id": "asset-camera-a",
                "stream_id": "video-0",
                "source_start": "8",
                "timeline_start": "2",
                "duration": "2",
            }
        )

        with expect_core_error(self, ErrorCode.CLIP_OVERLAP):
            _compile(plan)

    def test_rejects_unknown_item_type(self) -> None:
        plan = make_plan()
        plan["timeline"]["items"][0]["type"] = "transition"

        with expect_core_error(self, ErrorCode.INVALID_CLIP):
            _compile(plan)


def make_plan() -> dict[str, object]:
    return deepcopy(
        {
            "schema": SIMPLE_PLAN_SCHEMA,
            "project": {
                "id": "project-demo",
                "name": "Demo Project",
                "metadata": {
                    "movix.ai": {
                        "prompt": "make a short product intro",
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
                ],
            },
        }
    )


def _compile(plan: object) -> Project:
    return compile_simple_plan(
        plan,
        sequence_id="sequence-main",
        sequence_name="Program",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_document_context=ProjectDocumentContext(
            MediaPathFlavor.POSIX, "/project/Edit.mov"
        ),
    )
