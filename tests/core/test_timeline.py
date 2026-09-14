from unittest import TestCase

from movix.core import (
    ConformPolicy,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)

from tests.core.support import (
    expect_core_error,
    item_state,
    local_media_target,
    make_scenario,
)


class TimelineIdentityContractTests(TestCase):
    def test_track_ids_are_unique_within_timeline(self) -> None:
        scenario = make_scenario()
        with expect_core_error(self, ErrorCode.DUPLICATE_ID):
            scenario.editor.add_track(
                track_id=scenario.video_track.id,
                name="Duplicate",
                kind=TrackKind.VIDEO,
            )

    def test_referenced_asset_cannot_be_deleted(self) -> None:
        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-1",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        )
        with expect_core_error(self, ErrorCode.ENTITY_IN_USE):
            scenario.project.remove_asset(scenario.asset.id)

    def test_unreferenced_asset_removal_preserves_remaining_order(self) -> None:
        scenario = make_scenario()
        for asset_id in ("asset-2", "asset-3"):
            scenario.project.add_asset(
                asset_id=asset_id,
                name=f"Camera {asset_id}",
                semantic_media_target=local_media_target(
                    f"media/{asset_id}.mp4"
                ),
                streams=(
                    VideoStream(
                        id=f"{asset_id}-video",
                        duration=Time.seconds(5),
                        frame_rate=None,
                    ),
                ),
            )
        removed = scenario.project.remove_asset("asset-2")
        self.assertEqual(removed.id, "asset-2")
        self.assertEqual(
            [asset.id for asset in scenario.project.assets],
            ["asset-1", "asset-3"],
        )


class TimelineInsertionContractTests(TestCase):
    def test_media_clip_derives_timeline_range_from_at_and_source(self) -> None:
        scenario = make_scenario()
        clip = scenario.editor.insert_media_clip(
            clip_id="clip-1",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(5), Time.seconds(4)),
        )
        self.assertEqual(clip.source_range, TimeRange(Time.seconds(5), Time.seconds(4)))
        self.assertEqual(
            clip.timeline_range, TimeRange(Time.seconds(2), Time.seconds(4))
        )

    def test_track_items_are_sorted_by_time_then_id(self) -> None:
        scenario = make_scenario()
        for clip_id, at, source_start in (
            ("clip-b", 2, 2),
            ("clip-c", 0, 0),
            ("clip-a", 1, 4),
        ):
            scenario.editor.insert_media_clip(
                clip_id=clip_id,
                track_id=scenario.video_track.id,
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time.seconds(at),
                source_range=TimeRange(
                    Time.seconds(source_start), Time.seconds(1)
                ),
            )
        items = scenario.editor.timeline.get_track(scenario.video_track.id).items
        self.assertEqual([item.id for item in items], ["clip-c", "clip-a", "clip-b"])

    def test_same_track_overlap_is_rejected_atomically(self) -> None:
        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-1",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(0), Time.seconds(3)),
        )
        before = item_state(scenario.editor, scenario.video_track.id)
        with expect_core_error(self, ErrorCode.CLIP_OVERLAP):
            scenario.editor.insert_media_clip(
                clip_id="clip-2",
                track_id=scenario.video_track.id,
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time.seconds(2),
                source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
            )
        self.assertEqual(item_state(scenario.editor, scenario.video_track.id), before)

    def test_stream_and_track_kinds_must_match(self) -> None:
        scenario = make_scenario()
        with expect_core_error(self, ErrorCode.TRACK_TYPE_MISMATCH):
            scenario.editor.insert_media_clip(
                track_id=scenario.audio_track.id,
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time.seconds(0),
                source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            )

    def test_source_range_cannot_exceed_known_duration(self) -> None:
        scenario = make_scenario()
        with expect_core_error(self, ErrorCode.SOURCE_OUT_OF_BOUNDS):
            scenario.editor.insert_media_clip(
                track_id=scenario.video_track.id,
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time.seconds(0),
                source_range=TimeRange(Time.seconds(19), Time.seconds(2)),
            )

    def test_video_timeline_boundaries_must_align_to_edit_rate(self) -> None:
        scenario = make_scenario()
        with expect_core_error(self, ErrorCode.FRAME_MISALIGNED):
            scenario.editor.insert_media_clip(
                track_id=scenario.video_track.id,
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time(1, 100),
                source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            )

    def test_incompatible_video_rate_requires_explicit_conform(self) -> None:
        scenario = make_scenario(
            source_rate=FrameRate(24, 1), edit_rate=FrameRate(25, 1)
        )
        source_range = TimeRange(Time.seconds(0), Time.seconds(2))
        with expect_core_error(self, ErrorCode.CONFORM_REQUIRED):
            scenario.editor.insert_media_clip(
                track_id=scenario.video_track.id,
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time.seconds(0),
                source_range=source_range,
            )

        clip = scenario.editor.insert_media_clip(
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=source_range,
            conform=ConformPolicy.NEAREST_FRAME,
        )
        self.assertEqual(clip.conform, ConformPolicy.NEAREST_FRAME)

    def test_audio_source_boundaries_are_continuous_logical_time(self) -> None:
        scenario = make_scenario()
        source_range = TimeRange(Time(1, 44_100), Time.seconds(1))
        clip = scenario.editor.insert_media_clip(
            track_id=scenario.audio_track.id,
            asset_id=scenario.asset.id,
            stream_id="audio-0",
            at=Time.seconds(0),
            source_range=source_range,
        )
        self.assertEqual(clip.source_range, source_range)

    def test_text_clip_requires_subtitle_track(self) -> None:
        scenario = make_scenario()
        with expect_core_error(self, ErrorCode.TRACK_TYPE_MISMATCH):
            scenario.editor.insert_text_clip(
                track_id=scenario.video_track.id,
                text="Title",
                timeline_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            )

    def test_timeline_duration_is_maximum_item_end(self) -> None:
        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        )
        scenario.editor.insert_text_clip(
            track_id=scenario.subtitle_track.id,
            text="Late subtitle",
            timeline_range=TimeRange(Time.seconds(4), Time.seconds(2)),
        )
        self.assertEqual(scenario.editor.timeline.duration, Time.seconds(6))

    def test_clip_id_is_unique_across_tracks(self) -> None:
        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="shared-id",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
        )
        with expect_core_error(self, ErrorCode.DUPLICATE_ID):
            scenario.editor.insert_media_clip(
                clip_id="shared-id",
                track_id=scenario.audio_track.id,
                asset_id=scenario.asset.id,
                stream_id="audio-0",
                at=Time.seconds(0),
                source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            )

    def test_missing_track_asset_and_stream_are_rejected(self) -> None:
        scenario = make_scenario()
        operations = (
            lambda: scenario.editor.insert_media_clip(
                track_id="missing",
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time.seconds(0),
                source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            ),
            lambda: scenario.editor.insert_media_clip(
                track_id=scenario.video_track.id,
                asset_id="missing",
                stream_id="video-0",
                at=Time.seconds(0),
                source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            ),
            lambda: scenario.editor.insert_media_clip(
                track_id=scenario.video_track.id,
                asset_id=scenario.asset.id,
                stream_id="missing",
                at=Time.seconds(0),
                source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            ),
        )
        for operation in operations:
            with self.subTest(operation=operation):
                with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
                    operation()

    def test_audio_and_unknown_rate_video_reject_unsupported_conform(self) -> None:
        scenario = make_scenario()
        with expect_core_error(self, ErrorCode.UNSUPPORTED_CONFORM):
            scenario.editor.insert_media_clip(
                track_id=scenario.audio_track.id,
                asset_id=scenario.asset.id,
                stream_id="audio-0",
                at=Time.seconds(0),
                source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
                conform=ConformPolicy.NEAREST_FRAME,
            )

        unknown_rate = make_scenario(source_rate=None)
        with expect_core_error(self, ErrorCode.UNSUPPORTED_CONFORM):
            unknown_rate.editor.insert_media_clip(
                track_id=unknown_rate.video_track.id,
                asset_id=unknown_rate.asset.id,
                stream_id="video-0",
                at=Time.seconds(0),
                source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
                conform=ConformPolicy.NEAREST_FRAME,
            )

    def test_text_clip_overlap_is_rejected_atomically(self) -> None:
        scenario = make_scenario()
        scenario.editor.insert_text_clip(
            clip_id="text-1",
            track_id=scenario.subtitle_track.id,
            text="First",
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        )
        before = item_state(scenario.editor, scenario.subtitle_track.id)
        with expect_core_error(self, ErrorCode.CLIP_OVERLAP):
            scenario.editor.insert_text_clip(
                clip_id="text-2",
                track_id=scenario.subtitle_track.id,
                text="Second",
                timeline_range=TimeRange(Time.seconds(1), Time.seconds(2)),
            )
        self.assertEqual(item_state(scenario.editor, scenario.subtitle_track.id), before)
