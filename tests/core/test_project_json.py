from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from movix.core import (
    ConformPolicy,
    ErrorCode,
    PROJECT_JSON_SCHEMA,
    Project,
    Time,
    TimeRange,
)

from tests.core.support import expect_core_error, make_scenario


class ProjectJSONContractTests(TestCase):
    def test_project_round_trips_through_dict(self) -> None:
        project = _make_persisted_project()

        data = project.to_dict()
        restored = Project.from_dict(data)

        self.assertEqual(data["schema"], PROJECT_JSON_SCHEMA)
        self.assertEqual(restored.to_dict(), data)
        self.assertEqual(restored.main_timeline_id, "timeline-1")
        self.assertEqual(restored.get_timeline("timeline-1").duration, Time.seconds(4))

    def test_project_round_trips_through_json_file(self) -> None:
        project = _make_persisted_project()

        with TemporaryDirectory() as directory:
            path = Path(directory) / "project.movix.json"
            project.save_json(path)
            restored = Project.load_json(path)

        self.assertEqual(restored.to_dict(), project.to_dict())

    def test_from_dict_rejects_unsupported_schema(self) -> None:
        data = _make_persisted_project().to_dict()
        data["schema"] = "movix.project.v9"

        with expect_core_error(self, ErrorCode.UNSUPPORTED_OPERATION):
            Project.from_dict(data)

    def test_from_dict_rejects_non_integral_time_values(self) -> None:
        data = _make_persisted_project().to_dict()
        asset = data["assets"][0]  # type: ignore[index]
        stream = asset["streams"][0]  # type: ignore[index]
        duration = stream["duration"]  # type: ignore[index]
        duration["value"] = 1.5  # type: ignore[index]

        with expect_core_error(self, ErrorCode.INVALID_TIME):
            Project.from_dict(data)


def _make_persisted_project() -> Project:
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-v1",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(0),
        source_range=TimeRange(Time.seconds(5), Time.seconds(4)),
        name="Hero shot",
        conform=ConformPolicy.NONE,
        metadata={"movix.ai": {"plan_item_id": "scene-01"}},
    )
    scenario.editor.insert_media_clip(
        clip_id="clip-a1",
        track_id=scenario.audio_track.id,
        asset_id=scenario.asset.id,
        stream_id="audio-0",
        at=Time.seconds(0),
        source_range=TimeRange(Time.seconds(0), Time.seconds(4)),
        name="Camera audio",
    )
    scenario.editor.insert_text_clip(
        clip_id="text-1",
        track_id=scenario.subtitle_track.id,
        text="Movix v2",
        timeline_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        name="Title",
    )
    return scenario.project
