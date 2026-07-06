from unittest import TestCase

from movix.core import (
    ErrorCode,
    FrameRate,
    Project,
    Time,
    VideoStream,
)

from tests.core.support import expect_core_error


class ProjectContractTests(TestCase):
    def test_create_preserves_explicit_id_and_generates_default_id(self) -> None:
        explicit = Project.create(name="Explicit", project_id="project-fixed")
        generated = Project.create(name="Generated")
        self.assertEqual(explicit.id, "project-fixed")
        self.assertIsInstance(generated.id, str)
        self.assertTrue(generated.id)

    def test_add_asset_preserves_streams_and_supports_lookup(self) -> None:
        project = Project.create(name="Demo")
        stream = VideoStream(
            id="video-0",
            duration=Time.seconds(10),
            frame_rate=FrameRate(25, 1),
        )
        asset = project.add_asset(
            asset_id="asset-1",
            name="Camera",
            uri="media/camera.mp4",
            streams=(stream,),
        )
        self.assertEqual(project.get_asset(asset.id), asset)
        self.assertEqual(asset.get_stream("video-0"), stream)

    def test_asset_requires_at_least_one_unique_stream(self) -> None:
        project = Project.create(name="Demo")
        with expect_core_error(self, ErrorCode.INVALID_ASSET):
            project.add_asset(name="Empty", uri="media/empty.mp4", streams=())

        duplicate = VideoStream(id="video-0")
        with expect_core_error(self, ErrorCode.DUPLICATE_ID):
            project.add_asset(
                name="Duplicate",
                uri="media/duplicate.mp4",
                streams=(duplicate, duplicate),
            )

    def test_main_timeline_can_be_set_and_cleared(self) -> None:
        project = Project.create(name="Demo")
        timeline = project.create_timeline(
            name="Main", edit_rate=FrameRate(25, 1)
        )
        project.set_main_timeline(timeline.id)
        self.assertEqual(project.main_timeline_id, timeline.id)
        project.set_main_timeline(None)
        self.assertIsNone(project.main_timeline_id)

    def test_main_timeline_cannot_be_deleted_directly(self) -> None:
        project = Project.create(name="Demo")
        timeline = project.create_timeline(
            timeline_id="timeline-1",
            name="Main",
            edit_rate=FrameRate(25, 1),
        )
        project.set_main_timeline(timeline.id)
        with expect_core_error(self, ErrorCode.ENTITY_IN_USE):
            project.remove_timeline(timeline.id)
        self.assertEqual(project.get_timeline(timeline.id).id, timeline.id)

    def test_metadata_is_copied_and_exposed_read_only(self) -> None:
        metadata = {"movix.ai": {"labels": ["intro"]}}
        project = Project.create(name="Demo", metadata=metadata)
        metadata["movix.ai"]["labels"].append("changed")  # type: ignore[index,union-attr]
        self.assertEqual(project.metadata["movix.ai"], {"labels": ["intro"]})
        with self.assertRaises(TypeError):
            project.metadata["movix.ai"] = {}  # type: ignore[index]

    def test_invalid_metadata_namespace_is_rejected(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_METADATA):
            Project.create(name="Demo", metadata={"unscoped": {}})

    def test_project_validate_accepts_a_valid_project(self) -> None:
        project = Project.create(name="Demo")
        project.add_asset(
            name="Camera",
            uri="media/camera.mp4",
            streams=(VideoStream(id="video-0"),),
        )
        project.create_timeline(name="Main", edit_rate=FrameRate(25, 1))
        project.validate()

    def test_duplicate_asset_and_timeline_ids_are_rejected_atomically(self) -> None:
        project = Project.create(name="Demo")
        project.add_asset(
            asset_id="asset-1",
            name="Camera",
            uri="media/camera.mp4",
            streams=(VideoStream(id="video-0"),),
        )
        project.create_timeline(
            timeline_id="timeline-1",
            name="Main",
            edit_rate=FrameRate(25, 1),
        )

        with expect_core_error(self, ErrorCode.DUPLICATE_ID):
            project.add_asset(
                asset_id="asset-1",
                name="Duplicate",
                uri="media/duplicate.mp4",
                streams=(VideoStream(id="video-1"),),
            )
        with expect_core_error(self, ErrorCode.DUPLICATE_ID):
            project.create_timeline(
                timeline_id="timeline-1",
                name="Duplicate",
                edit_rate=FrameRate(25, 1),
            )
        self.assertEqual(len(project.assets), 1)
        self.assertEqual(len(project.timelines), 1)

    def test_unreferenced_asset_and_non_main_timeline_can_be_removed(self) -> None:
        project = Project.create(name="Demo")
        asset = project.add_asset(
            name="Camera",
            uri="media/camera.mp4",
            streams=(VideoStream(id="video-0"),),
        )
        timeline = project.create_timeline(
            name="Alternate", edit_rate=FrameRate(25, 1)
        )
        self.assertEqual(project.remove_asset(asset.id), asset)
        self.assertEqual(project.remove_timeline(timeline.id), timeline)
        self.assertEqual(project.assets, ())
        self.assertEqual(project.timelines, ())

    def test_missing_entities_and_main_timeline_are_rejected(self) -> None:
        project = Project.create(name="Demo")
        for operation in (
            lambda: project.get_asset("missing"),
            lambda: project.get_timeline("missing"),
            lambda: project.remove_asset("missing"),
            lambda: project.remove_timeline("missing"),
            lambda: project.set_main_timeline("missing"),
        ):
            with self.subTest(operation=operation):
                with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
                    operation()

    def test_collections_are_exposed_as_read_only_tuples(self) -> None:
        project = Project.create(name="Demo")
        project.add_asset(
            name="Camera",
            uri="media/camera.mp4",
            streams=(VideoStream(id="video-0"),),
        )
        project.create_timeline(name="Main", edit_rate=FrameRate(25, 1))
        self.assertIsInstance(project.assets, tuple)
        self.assertIsInstance(project.timelines, tuple)
        with self.assertRaises(AttributeError):
            project.assets.append(object())  # type: ignore[attr-defined]

    def test_timeline_starts_empty_and_editor_can_bind_to_it(self) -> None:
        project = Project.create(name="Demo")
        timeline = project.create_timeline(
            timeline_id="timeline-1",
            name="Main",
            edit_rate=FrameRate(25, 1),
        )
        editor = project.edit_timeline(timeline.id)
        self.assertEqual(timeline.tracks, ())
        self.assertEqual(timeline.duration, Time.zero())
        self.assertEqual(editor.timeline.id, timeline.id)

    def test_project_and_timeline_validate_basic_fields(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_PROJECT):
            Project.create(name=1)  # type: ignore[arg-type]

        project = Project.create(name="Demo")
        with expect_core_error(self, ErrorCode.INVALID_TIMELINE):
            project.create_timeline(
                name=1,  # type: ignore[arg-type]
                edit_rate=FrameRate(25, 1),
            )
        with expect_core_error(self, ErrorCode.INVALID_TIME):
            project.create_timeline(
                name="Invalid rate",
                edit_rate=25,  # type: ignore[arg-type]
            )
