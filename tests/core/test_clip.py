from dataclasses import FrozenInstanceError
from unittest import TestCase

from movix.core import (
    ConformPolicy,
    ErrorCode,
    MediaClip,
    TextClip,
    Time,
    TimeRange,
)

from tests.core.support import expect_core_error


class MediaClipContractTests(TestCase):
    def test_media_clip_preserves_valid_fields(self) -> None:
        clip = MediaClip(
            id="clip-1",
            name="Shot 1",
            asset_id="asset-1",
            stream_id="video-0",
            source_range=TimeRange(Time.seconds(5), Time.seconds(4)),
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(4)),
            conform=ConformPolicy.NONE,
        )
        self.assertEqual(clip.id, "clip-1")
        self.assertEqual(clip.name, "Shot 1")
        self.assertEqual(clip.asset_id, "asset-1")
        self.assertEqual(clip.stream_id, "video-0")
        self.assertEqual(clip.source_range.start, Time.seconds(5))
        self.assertEqual(clip.timeline_range.start, Time.seconds(0))
        self.assertEqual(clip.conform, ConformPolicy.NONE)

    def test_media_clip_validates_ids_name_and_conform(self) -> None:
        base = {
            "id": "clip-1",
            "name": "Shot",
            "asset_id": "asset-1",
            "stream_id": "video-0",
            "source_range": TimeRange(Time.seconds(0), Time.seconds(1)),
            "timeline_range": TimeRange(Time.seconds(0), Time.seconds(1)),
            "conform": ConformPolicy.NONE,
        }
        invalid_cases = (
            ({"id": ""}, ErrorCode.INVALID_ID),
            ({"asset_id": ""}, ErrorCode.INVALID_ID),
            ({"stream_id": ""}, ErrorCode.INVALID_ID),
            ({"name": 1}, ErrorCode.INVALID_CLIP),
            ({"conform": "none"}, ErrorCode.UNSUPPORTED_CONFORM),
        )
        for changes, error_code in invalid_cases:
            values = {**base, **changes}
            with self.subTest(changes=changes):
                with expect_core_error(self, error_code):
                    MediaClip(**values)  # type: ignore[arg-type]

    def test_media_clip_rejects_negative_ranges(self) -> None:
        for field_name in ("source_range", "timeline_range"):
            values = {
                "id": "clip-1",
                "name": "Shot",
                "asset_id": "asset-1",
                "stream_id": "video-0",
                "source_range": TimeRange(Time.seconds(0), Time.seconds(1)),
                "timeline_range": TimeRange(Time.seconds(0), Time.seconds(1)),
                "conform": ConformPolicy.NONE,
            }
            values[field_name] = TimeRange(Time.seconds(-1), Time.seconds(1))
            with self.subTest(field_name=field_name):
                with expect_core_error(self, ErrorCode.INVALID_TIME_RANGE):
                    MediaClip(**values)  # type: ignore[arg-type]

    def test_media_clip_requires_equal_source_and_timeline_duration(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_TIME_RANGE):
            MediaClip(
                id="clip-1",
                name="Shot",
                asset_id="asset-1",
                stream_id="video-0",
                source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
                timeline_range=TimeRange(Time.seconds(0), Time.seconds(1)),
                conform=ConformPolicy.NONE,
            )

    def test_media_clip_metadata_is_isolated(self) -> None:
        metadata = {"movix.clip": {"labels": ["hero"]}}
        clip = MediaClip(
            id="clip-1",
            name="Shot",
            asset_id="asset-1",
            stream_id="video-0",
            source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            conform=ConformPolicy.NONE,
            metadata=metadata,
        )
        metadata["movix.clip"]["labels"].append("changed")  # type: ignore[index,union-attr]
        self.assertEqual(clip.metadata["movix.clip"], {"labels": ["hero"]})


    def test_media_clip_mute_defaults_and_validates_boolean(self) -> None:
        clip = MediaClip(
            id="clip-1",
            name="Shot",
            asset_id="asset-1",
            stream_id="audio-0",
            source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            conform=ConformPolicy.NONE,
        )
        self.assertFalse(clip.muted)

        muted = MediaClip(
            id="clip-1",
            name="Shot",
            asset_id="asset-1",
            stream_id="audio-0",
            source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(1)),
            conform=ConformPolicy.NONE,
            muted=True,
        )
        self.assertTrue(muted.muted)
        with self.assertRaises(FrozenInstanceError):
            muted.muted = False  # type: ignore[misc]
        for invalid in (1, None, "true"):
            with self.subTest(invalid=invalid):
                with expect_core_error(self, ErrorCode.INVALID_CLIP):
                    MediaClip(
                        id="clip-1",
                        name="Shot",
                        asset_id="asset-1",
                        stream_id="audio-0",
                        source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
                        timeline_range=TimeRange(Time.seconds(0), Time.seconds(1)),
                        conform=ConformPolicy.NONE,
                        muted=invalid,  # type: ignore[arg-type]
                    )


class TextClipContractTests(TestCase):
    def test_text_clip_accepts_empty_text(self) -> None:
        clip = TextClip(
            id="text-1",
            name="Subtitle",
            text="",
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        )
        self.assertEqual(clip.text, "")

    def test_text_clip_validates_name_text_and_range(self) -> None:
        invalid_cases = (
            ({"name": 1, "text": "Title", "start": 0}, ErrorCode.INVALID_CLIP),
            ({"name": "Title", "text": 1, "start": 0}, ErrorCode.INVALID_CLIP),
            ({"name": "Title", "text": "Title", "start": -1}, ErrorCode.INVALID_TIME_RANGE),
        )
        for values, error_code in invalid_cases:
            with self.subTest(values=values):
                with expect_core_error(self, error_code):
                    TextClip(
                        id="text-1",
                        name=values["name"],  # type: ignore[arg-type]
                        text=values["text"],  # type: ignore[arg-type]
                        timeline_range=TimeRange(
                            Time.seconds(values["start"]), Time.seconds(1)
                        ),
                    )

    def test_text_clip_metadata_is_isolated(self) -> None:
        metadata = {"movix.subtitle": {"speaker": "narrator"}}
        clip = TextClip(
            id="text-1",
            name="Subtitle",
            text="Hello",
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(2)),
            metadata=metadata,
        )
        metadata["movix.subtitle"]["speaker"] = "changed"  # type: ignore[index]
        self.assertEqual(
            clip.metadata["movix.subtitle"], {"speaker": "narrator"}
        )

