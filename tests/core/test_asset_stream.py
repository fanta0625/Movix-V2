from math import inf
from unittest import TestCase

from movix.core import (
    AudioStream,
    ErrorCode,
    FrameRate,
    StreamKind,
    Time,
    VideoStream,
)

from tests.core.support import expect_core_error


class VideoStreamContractTests(TestCase):
    def test_video_stream_exposes_validated_fields_and_kind(self) -> None:
        stream = VideoStream(
            id="video-0",
            duration=Time.seconds(10),
            frame_rate=FrameRate(25, 1),
        )
        self.assertEqual(stream.id, "video-0")
        self.assertEqual(stream.duration, Time.seconds(10))
        self.assertEqual(stream.frame_rate, FrameRate(25, 1))
        self.assertEqual(stream.kind, StreamKind.VIDEO)

    def test_video_stream_allows_unknown_duration_and_frame_rate(self) -> None:
        stream = VideoStream(id="video-0")
        self.assertIsNone(stream.duration)
        self.assertIsNone(stream.frame_rate)

    def test_video_stream_rejects_non_positive_duration(self) -> None:
        for duration in (Time.zero(), Time.seconds(-1)):
            with self.subTest(duration=duration):
                with expect_core_error(self, ErrorCode.INVALID_TIME):
                    VideoStream(id="video-0", duration=duration)

    def test_video_stream_rejects_invalid_frame_rate_type(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_TIME):
            VideoStream(id="video-0", frame_rate=25)  # type: ignore[arg-type]


class AudioStreamContractTests(TestCase):
    def test_audio_stream_exposes_validated_fields_and_kind(self) -> None:
        stream = AudioStream(
            id="audio-0",
            duration=Time.seconds(10),
            sample_rate=48_000,
        )
        self.assertEqual(stream.id, "audio-0")
        self.assertEqual(stream.duration, Time.seconds(10))
        self.assertEqual(stream.sample_rate, 48_000)
        self.assertEqual(stream.kind, StreamKind.AUDIO)

    def test_audio_stream_allows_unknown_duration_and_sample_rate(self) -> None:
        stream = AudioStream(id="audio-0")
        self.assertIsNone(stream.duration)
        self.assertIsNone(stream.sample_rate)

    def test_audio_stream_rejects_invalid_sample_rate(self) -> None:
        for sample_rate in (0, -1, True):
            with self.subTest(sample_rate=sample_rate):
                with expect_core_error(self, ErrorCode.INVALID_TIME):
                    AudioStream(id="audio-0", sample_rate=sample_rate)


class AssetStreamIdentityContractTests(TestCase):
    def test_stream_id_must_be_non_empty(self) -> None:
        for stream_id in ("", "   "):
            with self.subTest(stream_id=stream_id):
                with expect_core_error(self, ErrorCode.INVALID_ID):
                    VideoStream(id=stream_id)

    def test_stream_id_must_be_a_string(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_ID):
            AudioStream(id=1)  # type: ignore[arg-type]


class AssetStreamMetadataContractTests(TestCase):
    def test_metadata_is_deep_copied_and_exposed_as_snapshot(self) -> None:
        source = {"movix.capture": {"labels": ["camera-a"]}}
        stream = VideoStream(id="video-0", metadata=source)

        source["movix.capture"]["labels"].append("changed")  # type: ignore[index,union-attr]
        first_view = stream.metadata
        self.assertEqual(first_view["movix.capture"], {"labels": ["camera-a"]})

        first_view["movix.capture"]["labels"].append("view-change")  # type: ignore[index,union-attr]
        self.assertEqual(
            stream.metadata["movix.capture"], {"labels": ["camera-a"]}
        )
        with self.assertRaises(TypeError):
            first_view["movix.capture"] = {}  # type: ignore[index]

    def test_supported_metadata_namespaces_are_accepted(self) -> None:
        stream = AudioStream(
            id="audio-0",
            metadata={
                "movix.audio": {},
                "plugin.noise_reduction": {},
                "adapter.otio": {},
            },
        )
        self.assertEqual(set(stream.metadata), {
            "movix.audio",
            "plugin.noise_reduction",
            "adapter.otio",
        })

    def test_invalid_metadata_is_rejected(self) -> None:
        invalid_values = (
            {"unscoped": {}},
            {"movix.audio": inf},
            {"movix.audio": object()},
            {"movix.audio": {1: "non-string key"}},
        )
        for metadata in invalid_values:
            with self.subTest(metadata=metadata):
                with expect_core_error(self, ErrorCode.INVALID_METADATA):
                    AudioStream(id="audio-0", metadata=metadata)  # type: ignore[arg-type]

