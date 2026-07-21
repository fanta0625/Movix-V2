from __future__ import annotations

from dataclasses import FrozenInstanceError
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from movix.app import AVPreviewCoordinator, FakePlaybackClock, TimelineEditCoordinator
from movix.core import ErrorCode, FrameRate, Project, Time, TimeRange
from movix.ui import (
    DeleteClipIntent,
    MoveClipIntent,
    SplitClipIntent,
    TrimClipEndIntent,
    TrimClipStartIntent,
)

from tests.core.support import make_scenario


class TimelineEditCoordinatorContractTests(TestCase):
    def test_apply_move_intent_updates_core_and_returns_new_view_model(self) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
            pixels_per_second=50,
        )

        result = coordinator.apply_move_intent(
            MoveClipIntent(clip_id="clip-video", new_start=Time.seconds(3))
        )

        self.assertTrue(result.accepted)
        self.assertTrue(coordinator.is_dirty)
        self.assertIsNone(result.error)
        moved = scenario.project.get_timeline("timeline-1").get_item("clip-video")
        self.assertEqual(moved.timeline_range.start, Time.seconds(3))
        clips_by_id = {clip.id: clip for clip in result.view_model.clips}
        self.assertEqual(clips_by_id["clip-video"].start, Time.seconds(3))
        self.assertEqual(clips_by_id["clip-video"].x, Fraction(150, 1))

    def test_rejected_move_returns_error_and_current_core_view_model(self) -> None:
        scenario = _make_scenario_with_video_clip()
        scenario.editor.insert_media_clip(
            clip_id="clip-blocker",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(3),
            source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
        )
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
        )
        before_project = scenario.project.to_dict()

        result = coordinator.apply_move_intent(
            MoveClipIntent(clip_id="clip-video", new_start=Time.seconds(4))
        )

        self.assertFalse(result.accepted)
        self.assertFalse(coordinator.is_dirty)
        self.assertIsNotNone(result.error)
        self.assertEqual(result.error.code, ErrorCode.CLIP_OVERLAP)
        self.assertEqual(scenario.project.to_dict(), before_project)
        clips_by_id = {clip.id: clip for clip in result.view_model.clips}
        self.assertEqual(clips_by_id["clip-video"].start, Time.zero())
        self.assertEqual(clips_by_id["clip-blocker"].start, Time.seconds(3))

    def test_apply_move_intent_does_not_auto_save_project_json(self) -> None:
        scenario = _make_scenario_with_video_clip()
        saved_paths: list[object] = []

        def save_json(path: object) -> None:
            saved_paths.append(path)

        scenario.project.save_json = save_json  # type: ignore[method-assign]
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
            project_json_path="project.movix.json",
        )

        result = coordinator.apply_move_intent(
            MoveClipIntent(clip_id="clip-video", new_start=Time.seconds(3))
        )

        self.assertTrue(result.accepted)
        self.assertTrue(coordinator.is_dirty)
        self.assertEqual(saved_paths, [])

    def test_save_project_requires_project_json_path(self) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
        )

        self.assertFalse(coordinator.can_save)
        self.assertIsNone(coordinator.project_json_path)
        with self.assertRaisesRegex(ValueError, "project_json_path"):
            coordinator.save_project()

    def test_explicit_save_persists_current_core_project_and_can_reload(self) -> None:
        scenario = _make_scenario_with_video_clip()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "project.movix.json"
            scenario.project.save_json(path)
            coordinator = TimelineEditCoordinator(
                project=scenario.project,
                timeline_id=scenario.editor.timeline.id,
                project_json_path=path,
            )

            result = coordinator.apply_move_intent(
                MoveClipIntent(clip_id="clip-video", new_start=Time.seconds(3))
            )
            restored_before_save = Project.load_json(path)

            saved_path = coordinator.save_project()
            restored_after_save = Project.load_json(path)

        self.assertTrue(result.accepted)
        self.assertEqual(saved_path, path)
        self.assertFalse(coordinator.is_dirty)
        before_item = restored_before_save.get_timeline("timeline-1").get_item(
            "clip-video"
        )
        after_item = restored_after_save.get_timeline("timeline-1").get_item(
            "clip-video"
        )
        self.assertEqual(before_item.timeline_range.start, Time.zero())
        self.assertEqual(after_item.timeline_range.start, Time.seconds(3))

    def test_move_clip_intent_is_exported_from_pure_ui_package(self) -> None:
        from movix.ui import MoveClipIntent as PureMoveClipIntent

        self.assertIs(PureMoveClipIntent, MoveClipIntent)

    def test_delete_and_split_intents_are_immutable_and_exported(self) -> None:
        delete_intent = DeleteClipIntent(clip_id="clip-video")
        split_intent = SplitClipIntent(clip_id="clip-video", at=Time.seconds(1))

        with self.assertRaises(FrozenInstanceError):
            delete_intent.clip_id = "other"  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            split_intent.at = Time.seconds(2)  # type: ignore[misc]

        from movix.ui import (
            DeleteClipIntent as PureDeleteClipIntent,
            SplitClipIntent as PureSplitClipIntent,
        )

        self.assertIs(PureDeleteClipIntent, DeleteClipIntent)
        self.assertIs(PureSplitClipIntent, SplitClipIntent)

    def test_app_layer_does_not_import_qt_or_pyside6(self) -> None:
        app_root = Path(__file__).resolve().parents[2] / "src" / "movix" / "app"
        source = "\n".join(
            path.read_text(encoding="utf-8") for path in app_root.glob("*.py")
        )

        self.assertNotIn("movix.ui.qt", source)
        self.assertNotIn("PySide6", source)

    def test_qt_layer_does_not_call_timeline_editor_directly(self) -> None:
        qt_root = Path(__file__).resolve().parents[2] / "src" / "movix" / "ui" / "qt"
        source = "\n".join(
            path.read_text(encoding="utf-8") for path in qt_root.glob("*.py")
        )

        self.assertNotIn("TimelineEditor", source)
        self.assertNotIn("edit_timeline", source)
        self.assertNotIn("save_json", source)

    def test_apply_trim_start_intent_updates_core_and_returns_new_view_model(
        self,
    ) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
            pixels_per_second=50,
        )

        result = coordinator.apply_trim_start_intent(
            TrimClipStartIntent(clip_id="clip-video", new_start=Time.seconds(1))
        )

        self.assertTrue(result.accepted)
        self.assertTrue(coordinator.is_dirty)
        trimmed = scenario.project.get_timeline("timeline-1").get_item("clip-video")
        self.assertEqual(
            trimmed.timeline_range, TimeRange(Time.seconds(1), Time.seconds(1))
        )
        self.assertEqual(
            trimmed.source_range, TimeRange(Time.seconds(1), Time.seconds(1))
        )
        clips_by_id = {clip.id: clip for clip in result.view_model.clips}
        self.assertEqual(clips_by_id["clip-video"].start, Time.seconds(1))
        self.assertEqual(clips_by_id["clip-video"].x, Fraction(50, 1))
        self.assertEqual(clips_by_id["clip-video"].width, Fraction(50, 1))

    def test_apply_trim_end_intent_updates_core_and_returns_new_view_model(self) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
            pixels_per_second=50,
        )

        result = coordinator.apply_trim_end_intent(
            TrimClipEndIntent(clip_id="clip-video", new_end=Time.seconds(1))
        )

        self.assertTrue(result.accepted)
        self.assertTrue(coordinator.is_dirty)
        trimmed = scenario.project.get_timeline("timeline-1").get_item("clip-video")
        self.assertEqual(
            trimmed.timeline_range, TimeRange(Time.zero(), Time.seconds(1))
        )
        self.assertEqual(
            trimmed.source_range, TimeRange(Time.zero(), Time.seconds(1))
        )
        clips_by_id = {clip.id: clip for clip in result.view_model.clips}
        self.assertEqual(clips_by_id["clip-video"].start, Time.zero())
        self.assertEqual(clips_by_id["clip-video"].width, Fraction(50, 1))

    def test_outward_trim_end_clamps_to_known_source_duration(self) -> None:
        project = Project.load_json(_real_preview_project_path())
        coordinator = TimelineEditCoordinator(
            project=project,
            timeline_id="timeline-main",
        )
        edit_rate = project.get_timeline("timeline-main").edit_rate

        result = coordinator.apply_trim_end_intent(
            TrimClipEndIntent(
                clip_id="clip-overlay",
                new_end=Time.seconds(2),
            )
        )

        self.assertTrue(result.accepted)
        self.assertIsNone(result.error)
        trimmed = project.get_timeline("timeline-main").get_item("clip-overlay")
        self.assertEqual(trimmed.timeline_range.end, Time.frames(20, edit_rate))
        self.assertEqual(trimmed.source_range.end, Time.seconds(2))

    def test_trim_end_can_restore_inward_trim_and_overdrag_keeps_extension(self) -> None:
        project = Project.load_json(_real_preview_project_path())
        coordinator = TimelineEditCoordinator(
            project=project,
            timeline_id="timeline-main",
        )
        edit_rate = project.get_timeline("timeline-main").edit_rate

        inward = coordinator.apply_trim_end_intent(
            TrimClipEndIntent(
                clip_id="clip-overlay",
                new_end=Time.frames(11, edit_rate),
            )
        )
        restored = coordinator.apply_trim_end_intent(
            TrimClipEndIntent(
                clip_id="clip-overlay",
                new_end=Time.frames(13, edit_rate),
            )
        )
        inward_again = coordinator.apply_trim_end_intent(
            TrimClipEndIntent(
                clip_id="clip-overlay",
                new_end=Time.frames(11, edit_rate),
            )
        )
        overdragged = coordinator.apply_trim_end_intent(
            TrimClipEndIntent(
                clip_id="clip-overlay",
                new_end=Time.seconds(2),
            )
        )

        self.assertTrue(inward.accepted)
        self.assertTrue(restored.accepted)
        self.assertTrue(inward_again.accepted)
        self.assertTrue(overdragged.accepted)
        clip = project.get_timeline("timeline-main").get_item("clip-overlay")
        self.assertEqual(clip.timeline_range.end, Time.frames(20, edit_rate))
        self.assertEqual(clip.source_range.end, Time.seconds(2))
        undone = coordinator.undo()
        self.assertTrue(undone.accepted)
        clip = project.get_timeline("timeline-main").get_item("clip-overlay")
        self.assertEqual(clip.timeline_range.end, Time.frames(11, edit_rate))

    def test_outward_trim_clamps_to_adjacent_clip_without_overlap(self) -> None:
        project = Project.load_json(_real_preview_project_path())
        coordinator = TimelineEditCoordinator(
            project=project,
            timeline_id="timeline-main",
        )

        result = coordinator.apply_trim_end_intent(
            TrimClipEndIntent(
                clip_id="clip-base-a",
                new_end=Time.seconds(2),
            )
        )

        self.assertTrue(result.accepted)
        clip = project.get_timeline("timeline-main").get_item("clip-base-a")
        self.assertEqual(clip.timeline_range.end, Time.seconds(1))

    def test_outward_trim_start_clamps_to_timeline_and_previous_clip(self) -> None:
        project = Project.load_json(_real_preview_project_path())
        coordinator = TimelineEditCoordinator(
            project=project,
            timeline_id="timeline-main",
        )

        timeline_clamped = coordinator.apply_trim_start_intent(
            TrimClipStartIntent(
                clip_id="clip-overlay",
                new_start=Time.seconds(-1),
            )
        )
        neighbor_clamped = coordinator.apply_trim_start_intent(
            TrimClipStartIntent(
                clip_id="clip-base-b",
                new_start=Time.zero(),
            )
        )

        self.assertTrue(timeline_clamped.accepted)
        self.assertTrue(neighbor_clamped.accepted)
        timeline = project.get_timeline("timeline-main")
        self.assertEqual(
            timeline.get_item("clip-overlay").timeline_range.start,
            Time.zero(),
        )
        self.assertEqual(
            timeline.get_item("clip-base-b").timeline_range.start,
            Time.seconds("3/5"),
        )

    def test_clamped_trim_moves_inward_to_a_source_aligned_frame(self) -> None:
        scenario = make_scenario(
            source_rate=FrameRate(25, 1),
            edit_rate=FrameRate(50, 1),
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-video",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.zero(),
            source_range=TimeRange(Time.zero(), Time.seconds(1)),
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-blocker",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds("3/2"),
            source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
        )
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
        )

        result = coordinator.apply_trim_end_intent(
            TrimClipEndIntent(
                clip_id="clip-video",
                new_end=Time.seconds(3),
            )
        )

        self.assertTrue(result.accepted)
        clip = scenario.project.get_timeline("timeline-1").get_item("clip-video")
        self.assertEqual(clip.timeline_range.end, Time.frames(74, FrameRate(50, 1)))
        self.assertEqual(clip.source_range.end, Time.frames(37, FrameRate(25, 1)))

    def test_rejected_trim_returns_error_and_preserves_project_and_dirty_state(self) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
        )
        before_project = scenario.project.to_dict()

        result = coordinator.apply_trim_start_intent(
            TrimClipStartIntent(clip_id="clip-video", new_start=Time.seconds(-1))
        )

        self.assertFalse(result.accepted)
        self.assertFalse(coordinator.is_dirty)
        self.assertIsNotNone(result.error)
        self.assertEqual(result.error.code, ErrorCode.INVALID_TIME_RANGE)
        self.assertEqual(scenario.project.to_dict(), before_project)
        clips_by_id = {clip.id: clip for clip in result.view_model.clips}
        self.assertEqual(clips_by_id["clip-video"].start, Time.zero())
        self.assertEqual(clips_by_id["clip-video"].duration, Time.seconds(2))


    def test_explicit_save_persists_trimmed_core_project_and_can_reload(self) -> None:
        scenario = _make_scenario_with_video_clip()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "project.movix.json"
            scenario.project.save_json(path)
            coordinator = TimelineEditCoordinator(
                project=scenario.project,
                timeline_id=scenario.editor.timeline.id,
                project_json_path=path,
            )

            result = coordinator.apply_trim_end_intent(
                TrimClipEndIntent(clip_id="clip-video", new_end=Time.seconds(1))
            )
            coordinator.save_project()
            restored = Project.load_json(path)

        self.assertTrue(result.accepted)
        self.assertFalse(coordinator.is_dirty)
        restored_item = restored.get_timeline("timeline-1").get_item("clip-video")
        self.assertEqual(
            restored_item.timeline_range, TimeRange(Time.zero(), Time.seconds(1))
        )
        self.assertEqual(
            restored_item.source_range, TimeRange(Time.zero(), Time.seconds(1))
        )
    def test_trim_clip_intents_are_immutable_and_exported_from_pure_ui_package(
        self,
    ) -> None:
        start_intent = TrimClipStartIntent(
            clip_id="clip-video", new_start=Time.seconds(1)
        )
        end_intent = TrimClipEndIntent(
            clip_id="clip-video", new_end=Time.seconds(1)
        )

        with self.assertRaises(FrozenInstanceError):
            start_intent.new_start = Time.seconds(2)  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            end_intent.new_end = Time.seconds(2)  # type: ignore[misc]

        from movix.ui import (
            TrimClipEndIntent as PureTrimClipEndIntent,
            TrimClipStartIntent as PureTrimClipStartIntent,
        )

        self.assertIs(PureTrimClipStartIntent, TrimClipStartIntent)
        self.assertIs(PureTrimClipEndIntent, TrimClipEndIntent)


    def test_undo_and_redo_rebuild_view_model_from_session_history(self) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
        )

        assert coordinator.apply_move_intent(
            MoveClipIntent(clip_id="clip-video", new_start=Time.seconds(3))
        ).accepted
        undone = coordinator.undo()
        redone = coordinator.redo()

        self.assertTrue(undone.accepted)
        self.assertTrue(redone.accepted)
        self.assertTrue(coordinator.is_dirty)
        self.assertTrue(coordinator.can_undo)
        self.assertFalse(coordinator.can_redo)
        clips_by_id = {clip.id: clip for clip in redone.view_model.clips}
        self.assertEqual(clips_by_id["clip-video"].start, Time.seconds(3))

    def test_delete_intent_and_history_rebuild_view_model(self) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
        )

        deleted = coordinator.apply_delete_intent(DeleteClipIntent(clip_id="clip-video"))
        undone = coordinator.undo()
        redone = coordinator.redo()

        self.assertTrue(deleted.accepted)
        self.assertNotIn("clip-video", {clip.id for clip in deleted.view_model.clips})
        self.assertTrue(undone.accepted)
        self.assertIn("clip-video", {clip.id for clip in undone.view_model.clips})
        self.assertTrue(redone.accepted)
        self.assertNotIn("clip-video", {clip.id for clip in redone.view_model.clips})
        self.assertTrue(coordinator.is_dirty)
        self.assertTrue(coordinator.can_undo)
        self.assertFalse(coordinator.can_redo)

    def test_split_intent_and_history_rebuild_view_model_with_stable_right_id(
        self,
    ) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
        )

        split = coordinator.apply_split_intent(
            SplitClipIntent(clip_id="clip-video", at=Time.seconds(1))
        )
        right_id = next(clip.id for clip in split.view_model.clips if clip.id != "clip-video")
        undone = coordinator.undo()
        redone = coordinator.redo()

        self.assertTrue(split.accepted)
        self.assertEqual(len(split.view_model.clips), 2)
        self.assertTrue(undone.accepted)
        self.assertEqual([clip.id for clip in undone.view_model.clips], ["clip-video"])
        self.assertTrue(redone.accepted)
        self.assertIn(right_id, {clip.id for clip in redone.view_model.clips})
        self.assertTrue(coordinator.can_undo)
        self.assertFalse(coordinator.can_redo)
        self.assertTrue(coordinator.is_dirty)

    def test_rejected_structural_intents_rebuild_current_view_model_and_validate_types(
        self,
    ) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
        )

        missing = coordinator.apply_delete_intent(DeleteClipIntent(clip_id="missing"))
        invalid_split = coordinator.apply_split_intent(
            SplitClipIntent(clip_id="clip-video", at=Time.zero())
        )

        self.assertFalse(missing.accepted)
        self.assertEqual(missing.error.code, ErrorCode.ENTITY_NOT_FOUND)
        self.assertIn("clip-video", {clip.id for clip in missing.view_model.clips})
        self.assertFalse(invalid_split.accepted)
        self.assertEqual(invalid_split.error.code, ErrorCode.INVALID_TIME_RANGE)
        self.assertIn("clip-video", {clip.id for clip in invalid_split.view_model.clips})
        self.assertFalse(coordinator.is_dirty)
        with self.assertRaises(TypeError):
            coordinator.apply_delete_intent(object())  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            coordinator.apply_split_intent(object())  # type: ignore[arg-type]

    def test_private_av_preview_binding_is_one_way_and_idempotent(self) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
        )
        preview = AVPreviewCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
            clock=FakePlaybackClock(),
        )
        replacement = AVPreviewCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
            clock=FakePlaybackClock(),
        )
        coordinator_identity = coordinator

        self.assertIs(coordinator._bind_av_preview(preview), preview)
        self.assertIs(coordinator._bind_av_preview(preview), preview)
        self.assertIs(coordinator, coordinator_identity)
        self.assertIs(coordinator.av_preview, preview)
        with self.assertRaisesRegex(ValueError, "replace"):
            coordinator._bind_av_preview(replacement)
        with self.assertRaisesRegex(ValueError, "unbind"):
            coordinator._bind_av_preview(None)
        self.assertIs(coordinator.av_preview, preview)

    def test_private_av_preview_binding_rejects_identity_and_type_without_mutation(
        self,
    ) -> None:
        scenario = _make_scenario_with_video_clip()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
        )
        other_project_preview = AVPreviewCoordinator(
            project=_make_scenario_with_video_clip().project,
            timeline_id="timeline-1",
            clock=FakePlaybackClock(),
        )
        other_timeline = scenario.project.create_timeline(
            name="Other timeline",
            edit_rate=FrameRate(24, 1),
        )
        other_timeline_preview = AVPreviewCoordinator(
            project=scenario.project,
            timeline_id=other_timeline.id,
            clock=FakePlaybackClock(),
        )

        with self.assertRaisesRegex(TypeError, "AVPreviewCoordinator"):
            coordinator._bind_av_preview(object())  # type: ignore[arg-type]
        with self.assertRaisesRegex(ValueError, "Project"):
            coordinator._bind_av_preview(other_project_preview)
        with self.assertRaisesRegex(ValueError, "Timeline"):
            coordinator._bind_av_preview(other_timeline_preview)
        self.assertIsNone(coordinator.av_preview)


def _make_scenario_with_video_clip():
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-video",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        name="Hero shot",
    )
    return scenario


def _real_preview_project_path() -> Path:
    return (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "media"
        / "preview_project.movix.json"
    )
