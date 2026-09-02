from movix.core import create_project_semantic_snapshot
from unittest import TestCase

from movix.core import ErrorCode, Time, TimeRange, TrackKind

from tests.core.support import expect_core_error, item_state, make_scenario


class TimelineEditingContractTests(TestCase):
    def _insert_video(self):
        scenario = make_scenario()
        clip = scenario.editor.insert_media_clip(
            clip_id="clip-1",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(5), Time.seconds(4)),
        )
        return scenario, clip

    def test_move_changes_timeline_start_but_not_source_range(self) -> None:
        scenario, clip = self._insert_video()
        moved = scenario.editor.move(clip.id, new_start=Time.seconds(3))
        self.assertEqual(moved.source_range, TimeRange(Time.seconds(5), Time.seconds(4)))
        self.assertEqual(
            moved.timeline_range, TimeRange(Time.seconds(3), Time.seconds(4))
        )

    def test_move_between_compatible_tracks_preserves_id(self) -> None:
        scenario, clip = self._insert_video()
        v2 = scenario.editor.add_track(name="V2", kind=TrackKind.VIDEO)
        moved = scenario.editor.move(
            clip.id, new_start=Time.seconds(1), target_track_id=v2.id
        )
        self.assertEqual(moved.id, clip.id)
        self.assertEqual(scenario.editor.timeline.get_track(v2.id).items[0].id, clip.id)
        self.assertEqual(
            scenario.editor.timeline.get_track(scenario.video_track.id).items, ()
        )

    def test_trim_start_uses_trim_in_place_semantics(self) -> None:
        scenario, clip = self._insert_video()
        trimmed = scenario.editor.trim_start(clip.id, Time.seconds(1))
        self.assertEqual(
            trimmed.source_range, TimeRange(Time.seconds(6), Time.seconds(3))
        )
        self.assertEqual(
            trimmed.timeline_range, TimeRange(Time.seconds(1), Time.seconds(3))
        )

    def test_trim_end_keeps_both_starts(self) -> None:
        scenario, clip = self._insert_video()
        trimmed = scenario.editor.trim_end(clip.id, Time.seconds(3))
        self.assertEqual(
            trimmed.source_range, TimeRange(Time.seconds(5), Time.seconds(3))
        )
        self.assertEqual(
            trimmed.timeline_range, TimeRange(Time.seconds(0), Time.seconds(3))
        )

    def test_trim_rejects_timeline_start_before_zero_atomically(self) -> None:
        scenario, clip = self._insert_video()
        before = item_state(scenario.editor, scenario.video_track.id)
        with expect_core_error(self, ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.trim_start(clip.id, Time.seconds(-1))
        self.assertEqual(item_state(scenario.editor, scenario.video_track.id), before)

    def test_trim_start_can_extend_media_clip_and_source_range(self) -> None:
        scenario = make_scenario()
        clip = scenario.editor.insert_media_clip(
            clip_id="clip-extend-start",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(7), Time.seconds(2)),
        )

        extended = scenario.editor.trim_start(clip.id, Time.seconds(1))

        self.assertEqual(
            extended.timeline_range, TimeRange(Time.seconds(1), Time.seconds(3))
        )
        self.assertEqual(
            extended.source_range, TimeRange(Time.seconds(6), Time.seconds(3))
        )

    def test_trim_end_can_extend_media_clip_and_source_range(self) -> None:
        scenario, clip = self._insert_video()

        extended = scenario.editor.trim_end(clip.id, Time.seconds(5))

        self.assertEqual(
            extended.timeline_range, TimeRange(Time.zero(), Time.seconds(5))
        )
        self.assertEqual(
            extended.source_range, TimeRange(Time.seconds(5), Time.seconds(5))
        )

    def test_trim_extension_rejects_source_duration_and_track_overlap_atomically(self) -> None:
        scenario = make_scenario()
        source_limited = scenario.editor.insert_media_clip(
            clip_id="clip-source-limited",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(17), Time.seconds(2)),
        )
        before_source = item_state(scenario.editor, scenario.video_track.id)
        with expect_core_error(self, ErrorCode.SOURCE_OUT_OF_BOUNDS):
            scenario.editor.trim_end(source_limited.id, Time.seconds(4))
        self.assertEqual(item_state(scenario.editor, scenario.video_track.id), before_source)

        scenario, clip = self._insert_video()
        scenario.editor.insert_media_clip(
            clip_id="clip-blocker",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(4),
            source_range=TimeRange(Time.seconds(10), Time.seconds(2)),
        )
        before_overlap = item_state(scenario.editor, scenario.video_track.id)
        with expect_core_error(self, ErrorCode.CLIP_OVERLAP):
            scenario.editor.trim_end(clip.id, Time.seconds(5))
        self.assertEqual(item_state(scenario.editor, scenario.video_track.id), before_overlap)

    def test_text_trim_can_extend_but_requires_timeline_frame_alignment(self) -> None:
        scenario = make_scenario()
        clip = scenario.editor.insert_text_clip(
            clip_id="text-extend",
            track_id=scenario.subtitle_track.id,
            text="Title",
            timeline_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        )

        extended = scenario.editor.trim_start(clip.id, Time.seconds(0))
        self.assertEqual(
            extended.timeline_range, TimeRange(Time.zero(), Time.seconds(3))
        )
        before = item_state(scenario.editor, scenario.subtitle_track.id)
        with expect_core_error(self, ErrorCode.FRAME_MISALIGNED):
            scenario.editor.trim_end(clip.id, Time.seconds("3.1"))
        self.assertEqual(item_state(scenario.editor, scenario.subtitle_track.id), before)

    def test_split_media_clip_partitions_ranges_and_ids(self) -> None:
        scenario, clip = self._insert_video()
        result = scenario.editor.split(clip.id, Time.seconds(2))
        self.assertEqual(result.left.id, clip.id)
        self.assertNotEqual(result.right.id, clip.id)
        self.assertEqual(
            result.left.source_range, TimeRange(Time.seconds(5), Time.seconds(2))
        )
        self.assertEqual(
            result.left.timeline_range, TimeRange(Time.seconds(0), Time.seconds(2))
        )
        self.assertEqual(
            result.right.source_range, TimeRange(Time.seconds(7), Time.seconds(2))
        )
        self.assertEqual(
            result.right.timeline_range, TimeRange(Time.seconds(2), Time.seconds(2))
        )

    def test_split_rejects_clip_boundaries(self) -> None:
        for at in (0, 4):
            with self.subTest(at=at):
                scenario, clip = self._insert_video()
                with expect_core_error(self, ErrorCode.INVALID_TIME_RANGE):
                    scenario.editor.split(clip.id, Time.seconds(at))

    def test_split_text_clip_copies_text(self) -> None:
        scenario = make_scenario()
        clip = scenario.editor.insert_text_clip(
            clip_id="text-1",
            track_id=scenario.subtitle_track.id,
            text="Do not split the text",
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(4)),
        )
        result = scenario.editor.split(clip.id, Time.seconds(2))
        self.assertEqual(result.left.text, clip.text)
        self.assertEqual(result.right.text, clip.text)
        self.assertEqual(
            result.left.timeline_range, TimeRange(Time.seconds(0), Time.seconds(2))
        )
        self.assertEqual(
            result.right.timeline_range, TimeRange(Time.seconds(2), Time.seconds(2))
        )

    def test_split_accepts_an_explicit_right_clip_id(self) -> None:
        scenario, clip = self._insert_video()

        result = scenario.editor.split(
            clip.id,
            Time.seconds(2),
            right_clip_id="clip-1-right",
        )

        self.assertEqual(result.left.id, clip.id)
        self.assertEqual(result.right.id, "clip-1-right")
        self.assertEqual(
            scenario.editor.timeline.get_item("clip-1-right"), result.right
        )

    def test_split_rejects_invalid_or_occupied_explicit_right_clip_id_atomically(
        self,
    ) -> None:
        cases = (
            ("", ErrorCode.INVALID_ID),
            ("clip-1", ErrorCode.DUPLICATE_ID),
            ("clip-existing", ErrorCode.DUPLICATE_ID),
        )
        for right_clip_id, error_code in cases:
            with self.subTest(right_clip_id=right_clip_id):
                scenario, clip = self._insert_video()
                scenario.editor.insert_media_clip(
                    clip_id="clip-existing",
                    track_id=scenario.video_track.id,
                    asset_id=scenario.asset.id,
                    stream_id="video-0",
                    at=Time.seconds(4),
                    source_range=TimeRange(Time.seconds(10), Time.seconds(2)),
                )
                before = create_project_semantic_snapshot(scenario.project)

                with expect_core_error(self, error_code):
                    scenario.editor.split(
                        clip.id,
                        Time.seconds(2),
                        right_clip_id=right_clip_id,
                    )

                self.assertEqual(create_project_semantic_snapshot(scenario.project), before)

    def test_merge_split_restores_a_media_clip(self) -> None:
        scenario = make_scenario()
        clip = scenario.editor.insert_media_clip(
            clip_id="clip-media",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(5), Time.seconds(4)),
            name="Opening shot",
            metadata={"movix.test": {"take": 1}},
        )
        before = create_project_semantic_snapshot(scenario.project)
        parts = scenario.editor.split(
            clip.id,
            Time.seconds(2),
            right_clip_id="clip-media-right",
        )

        merged = scenario.editor.merge_split(parts.left.id, parts.right.id)

        self.assertEqual(merged, clip)
        self.assertEqual(create_project_semantic_snapshot(scenario.project), before)

    def test_merge_split_restores_a_text_clip(self) -> None:
        scenario = make_scenario()
        clip = scenario.editor.insert_text_clip(
            clip_id="clip-text",
            track_id=scenario.subtitle_track.id,
            text="Movix v2",
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(4)),
            name="Opening title",
            metadata={"movix.test": {"language": "zh"}},
        )
        before = create_project_semantic_snapshot(scenario.project)
        parts = scenario.editor.split(
            clip.id,
            Time.seconds(2),
            right_clip_id="clip-text-right",
        )

        merged = scenario.editor.merge_split(parts.left.id, parts.right.id)

        self.assertEqual(merged, clip)
        self.assertEqual(create_project_semantic_snapshot(scenario.project), before)

    def test_merge_split_rejects_clips_on_different_tracks_atomically(self) -> None:
        scenario = make_scenario()
        second_track = scenario.editor.add_track(name="V2", kind=TrackKind.VIDEO)
        left = scenario.editor.insert_media_clip(
            clip_id="clip-left",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
        )
        right = scenario.editor.insert_media_clip(
            clip_id="clip-right",
            track_id=second_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(7), Time.seconds(2)),
        )

        self._assert_merge_rejected_atomically(scenario, left.id, right.id)

    def test_merge_split_rejects_non_continuous_timeline_ranges_atomically(self) -> None:
        scenario, clip = self._insert_video()
        parts = scenario.editor.split(clip.id, Time.seconds(2))
        scenario.editor.move(parts.right.id, new_start=Time.seconds(3))

        self._assert_merge_rejected_atomically(
            scenario,
            parts.left.id,
            parts.right.id,
        )

    def test_merge_split_rejects_incompatible_fields_atomically(self) -> None:
        scenario = make_scenario()
        left = scenario.editor.insert_media_clip(
            clip_id="clip-left",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
            name="Left",
        )
        right = scenario.editor.insert_media_clip(
            clip_id="clip-right",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(7), Time.seconds(2)),
            name="Right",
        )

        self._assert_merge_rejected_atomically(scenario, left.id, right.id)

    def test_merge_split_rejects_non_continuous_media_source_ranges_atomically(
        self,
    ) -> None:
        scenario, clip = self._insert_video()
        parts = scenario.editor.split(clip.id, Time.seconds(2))
        scenario.editor.trim_start(parts.right.id, Time.seconds(3))
        scenario.editor.move(parts.right.id, new_start=Time.seconds(2))

        self._assert_merge_rejected_atomically(
            scenario,
            parts.left.id,
            parts.right.id,
        )

    def test_merge_split_rejects_the_same_clip_id_atomically(self) -> None:
        scenario, clip = self._insert_video()
        parts = scenario.editor.split(clip.id, Time.seconds(2))

        self._assert_merge_rejected_atomically(
            scenario,
            parts.left.id,
            parts.left.id,
        )

    def test_merge_split_rejects_a_missing_clip_atomically(self) -> None:
        scenario, clip = self._insert_video()
        before = create_project_semantic_snapshot(scenario.project)

        with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
            scenario.editor.merge_split(clip.id, "missing")

        self.assertEqual(create_project_semantic_snapshot(scenario.project), before)

    def test_merge_split_rejects_incompatible_text_or_metadata_atomically(
        self,
    ) -> None:
        cases = (
            ("Different", {"movix.test": {"value": "same"}}),
            ("Same", {"movix.test": {"value": "different"}}),
        )
        for right_text, right_metadata in cases:
            with self.subTest(
                right_text=right_text,
                right_metadata=right_metadata,
            ):
                scenario = make_scenario()
                left = scenario.editor.insert_text_clip(
                    clip_id="text-left",
                    track_id=scenario.subtitle_track.id,
                    text="Same",
                    timeline_range=TimeRange(Time.seconds(0), Time.seconds(2)),
                    metadata={"movix.test": {"value": "same"}},
                )
                right = scenario.editor.insert_text_clip(
                    clip_id="text-right",
                    track_id=scenario.subtitle_track.id,
                    text=right_text,
                    timeline_range=TimeRange(Time.seconds(2), Time.seconds(2)),
                    metadata=right_metadata,
                )

                self._assert_merge_rejected_atomically(
                    scenario,
                    left.id,
                    right.id,
                )

    def test_delete_clip_returns_removed_item(self) -> None:
        scenario, clip = self._insert_video()
        removed = scenario.editor.delete_clip(clip.id)
        self.assertEqual(removed.id, clip.id)
        self.assertEqual(
            scenario.editor.timeline.get_track(scenario.video_track.id).items, ()
        )

    def test_non_empty_track_cannot_be_removed(self) -> None:
        scenario, _ = self._insert_video()
        with expect_core_error(self, ErrorCode.ENTITY_IN_USE):
            scenario.editor.remove_track(scenario.video_track.id)

    def test_reorder_track_changes_only_track_order(self) -> None:
        scenario = make_scenario()
        video_two = scenario.editor.add_track(
            name="V2",
            kind=TrackKind.VIDEO,
            track_id="track-v2",
        )
        audio_two = scenario.editor.add_track(
            name="A2",
            kind=TrackKind.AUDIO,
            track_id="track-a2",
        )
        subtitle_two = scenario.editor.add_track(
            name="S2",
            kind=TrackKind.SUBTITLE,
            track_id="track-s2",
        )

        scenario.editor.reorder_track(video_two.id, 0)
        self.assertEqual(
            [track.id for track in scenario.editor.timeline.tracks],
            [
                video_two.id,
                scenario.audio_track.id,
                scenario.subtitle_track.id,
                scenario.video_track.id,
                audio_two.id,
                subtitle_two.id,
            ],
        )

        scenario.editor.reorder_track(audio_two.id, 0)
        scenario.editor.reorder_track(subtitle_two.id, 0)
        self.assertEqual(
            [track.id for track in scenario.editor.timeline.tracks],
            [
                video_two.id,
                audio_two.id,
                subtitle_two.id,
                scenario.video_track.id,
                scenario.audio_track.id,
                scenario.subtitle_track.id,
            ],
        )

    def test_reorder_track_same_ordinal_is_a_no_op(self) -> None:
        scenario = make_scenario()
        before_timeline = scenario.editor.timeline
        returned = scenario.editor.reorder_track(scenario.video_track.id, 0)

        self.assertIs(returned, scenario.video_track)
        self.assertIs(scenario.editor.timeline, before_timeline)

    def test_reorder_track_preserves_other_kind_slots_and_track_fields(self) -> None:
        scenario = make_scenario()
        video_two = scenario.editor.add_track(
            name="V2",
            kind=TrackKind.VIDEO,
            track_id="track-v2",
            metadata={"movix.track": {"role": "secondary"}},
        )
        before = scenario.editor.timeline
        scenario.editor.reorder_track(video_two.id, 0)
        after = scenario.editor.timeline

        self.assertEqual(
            [track.id for track in after.tracks],
            [video_two.id, scenario.audio_track.id, scenario.subtitle_track.id,
             scenario.video_track.id],
        )
        self.assertEqual(
            tuple(track.id for track in before.tracks if track.kind is not TrackKind.VIDEO),
            tuple(track.id for track in after.tracks if track.kind is not TrackKind.VIDEO),
        )
        reordered = after.get_track(video_two.id)
        self.assertEqual(reordered.kind, video_two.kind)
        self.assertEqual(reordered.name, video_two.name)
        self.assertEqual(reordered.metadata, video_two.metadata)
        self.assertEqual(reordered.items, video_two.items)

    def test_invalid_track_order_is_rejected_atomically(self) -> None:
        scenario = make_scenario()
        before = tuple(track.id for track in scenario.editor.timeline.tracks)
        for target_ordinal in (True, -1, 1, 99):
            with self.subTest(target_ordinal=target_ordinal):
                with expect_core_error(self, ErrorCode.INVALID_TRACK_ORDER):
                    scenario.editor.reorder_track(
                        scenario.video_track.id,
                        target_ordinal,
                    )
                self.assertEqual(
                    tuple(track.id for track in scenario.editor.timeline.tracks),
                    before,
                )

    def test_rename_track_preserves_identity_attributes_items_and_order(self) -> None:
        scenario, clip = self._insert_video()
        before_timeline = scenario.editor.timeline
        before_track = before_timeline.get_track(scenario.video_track.id)

        renamed = scenario.editor.rename_track(before_track.id, "Primary V")

        after_timeline = scenario.editor.timeline
        after_track = after_timeline.get_track(before_track.id)
        self.assertEqual(renamed, after_track)
        self.assertEqual(after_track.name, "Primary V")
        self.assertEqual(after_track.id, before_track.id)
        self.assertEqual(after_track.kind, before_track.kind)
        self.assertEqual(after_track.metadata, before_track.metadata)
        self.assertEqual(after_track.items, before_track.items)
        self.assertEqual(
            tuple(track.id for track in after_timeline.tracks),
            tuple(track.id for track in before_timeline.tracks),
        )
        self.assertEqual(after_timeline.av_clip_links, before_timeline.av_clip_links)
        self.assertEqual(after_timeline.get_item(clip.id), clip)

    def test_rename_track_rejects_invalid_name_without_mutation(self) -> None:
        scenario = make_scenario()
        before_timeline = scenario.editor.timeline
        before_snapshot = create_project_semantic_snapshot(scenario.project)

        with expect_core_error(self, ErrorCode.INVALID_TRACK):
            scenario.editor.rename_track(scenario.video_track.id, None)  # type: ignore[arg-type]

        self.assertIs(scenario.editor.timeline, before_timeline)
        self.assertEqual(
            create_project_semantic_snapshot(scenario.project), before_snapshot
        )

    def test_rename_track_missing_target_and_same_name_are_atomic_no_ops(self) -> None:
        scenario = make_scenario()
        before_timeline = scenario.editor.timeline
        before_snapshot = create_project_semantic_snapshot(scenario.project)

        with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
            scenario.editor.rename_track("missing-track", "New name")

        returned = scenario.editor.rename_track(
            scenario.video_track.id,
            scenario.video_track.name,
        )
        self.assertIs(returned, scenario.video_track)
        self.assertIs(scenario.editor.timeline, before_timeline)
        self.assertEqual(
            create_project_semantic_snapshot(scenario.project), before_snapshot
        )

    def test_move_rejects_wrong_track_type_and_overlap_atomically(self) -> None:
        scenario, clip = self._insert_video()
        before = item_state(scenario.editor, scenario.video_track.id)
        with expect_core_error(self, ErrorCode.TRACK_TYPE_MISMATCH):
            scenario.editor.move(
                clip.id,
                new_start=Time.seconds(0),
                target_track_id=scenario.audio_track.id,
            )
        self.assertEqual(item_state(scenario.editor, scenario.video_track.id), before)

        v2 = scenario.editor.add_track(name="V2", kind=TrackKind.VIDEO)
        scenario.editor.insert_media_clip(
            clip_id="clip-v2",
            track_id=v2.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(10), Time.seconds(2)),
        )
        with expect_core_error(self, ErrorCode.CLIP_OVERLAP):
            scenario.editor.move(
                clip.id,
                new_start=Time.seconds(1),
                target_track_id=v2.id,
            )
        self.assertEqual(item_state(scenario.editor, scenario.video_track.id), before)

    def test_text_clip_can_move_and_trim_without_source_range(self) -> None:
        scenario = make_scenario()
        clip = scenario.editor.insert_text_clip(
            clip_id="text-1",
            track_id=scenario.subtitle_track.id,
            text="Title",
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(4)),
        )
        moved = scenario.editor.move(clip.id, new_start=Time.seconds(2))
        self.assertEqual(
            moved.timeline_range, TimeRange(Time.seconds(2), Time.seconds(4))
        )
        trimmed_start = scenario.editor.trim_start(clip.id, Time.seconds(3))
        self.assertEqual(
            trimmed_start.timeline_range,
            TimeRange(Time.seconds(3), Time.seconds(3)),
        )
        trimmed_end = scenario.editor.trim_end(clip.id, Time.seconds(5))
        self.assertEqual(
            trimmed_end.timeline_range,
            TimeRange(Time.seconds(3), Time.seconds(2)),
        )

    def test_trim_rejects_zero_length_atomically(self) -> None:
        scenario, clip = self._insert_video()
        before = item_state(scenario.editor, scenario.video_track.id)
        invalid_operations = (
            lambda: scenario.editor.trim_start(clip.id, Time.seconds(4)),
            lambda: scenario.editor.trim_end(clip.id, Time.seconds(0)),
        )
        for operation in invalid_operations:
            with self.subTest(operation=operation):
                with expect_core_error(self, ErrorCode.INVALID_TIME_RANGE):
                    operation()
                self.assertEqual(
                    item_state(scenario.editor, scenario.video_track.id), before
                )

    def test_split_rejects_times_outside_clip(self) -> None:
        for at in (-1, 5):
            with self.subTest(at=at):
                scenario, clip = self._insert_video()
                with expect_core_error(self, ErrorCode.INVALID_TIME_RANGE):
                    scenario.editor.split(clip.id, Time.seconds(at))

    def test_delete_missing_clip_is_rejected(self) -> None:
        scenario = make_scenario()
        with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
            scenario.editor.delete_clip("missing")

    def _assert_merge_rejected_atomically(
        self,
        scenario,
        left_clip_id: str,
        right_clip_id: str,
    ) -> None:
        before = create_project_semantic_snapshot(scenario.project)
        with expect_core_error(self, ErrorCode.INVALID_CLIP):
            scenario.editor.merge_split(left_clip_id, right_clip_id)
        self.assertEqual(create_project_semantic_snapshot(scenario.project), before)
