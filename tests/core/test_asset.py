from unittest import TestCase

from movix.core import (
    Asset,
    AudioStream,
    ErrorCode,
    FrameRate,
    Time,
    VideoStream,
)
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor

from tests.core.support import expect_core_error


def make_streams():
    return [
        VideoStream(
            id="video-0",
            duration=Time.seconds(10),
            frame_rate=FrameRate(25, 1),
        ),
        AudioStream(
            id="audio-0",
            duration=Time.seconds(10),
            sample_rate=48_000,
        ),
    ]


def make_target() -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/media/camera-a.mp4")


class AssetConstructionContractTests(TestCase):
    def test_asset_preserves_fields_and_stream_order(self) -> None:
        streams = make_streams()
        asset = Asset(
            id="asset-1",
            name="Camera A",
            semantic_media_target=make_target(),
            streams=streams,
        )
        self.assertEqual(asset.id, "asset-1")
        self.assertEqual(asset.name, "Camera A")
        self.assertEqual(asset.semantic_media_target, make_target())
        self.assertIsNone(asset.expected_media_baseline)
        self.assertEqual(asset.streams, tuple(streams))

    def test_asset_copies_stream_sequence(self) -> None:
        streams = make_streams()
        asset = Asset(
            id="asset-1",
            name="Camera A",
            semantic_media_target=make_target(),
            streams=streams,
        )
        streams.clear()
        self.assertEqual([stream.id for stream in asset.streams], ["video-0", "audio-0"])

    def test_confirmed_stream_ids_default_to_all_streams_and_keep_physical_order(
        self,
    ) -> None:
        streams = make_streams()
        asset = Asset(
            id="asset-1",
            name="Camera A",
            semantic_media_target=make_target(),
            streams=streams,
            confirmed_stream_ids=("audio-0", "video-0"),
        )
        self.assertEqual(asset.confirmed_stream_ids, ("video-0", "audio-0"))
        self.assertEqual(
            Asset(
                id="asset-2",
                name="Camera B",
                semantic_media_target=make_target(),
                streams=streams,
            ).confirmed_stream_ids,
            ("video-0", "audio-0"),
        )

    def test_confirmed_stream_ids_are_a_nonempty_subset_without_duplicates(self) -> None:
        fields = {
            "id": "asset-1",
            "name": "Camera A",
            "semantic_media_target": make_target(),
            "streams": make_streams(),
        }
        for confirmed, error_code in (
            (("missing",), ErrorCode.INVALID_ASSET),
            (("video-0", "video-0"), ErrorCode.DUPLICATE_ID),
            ((), ErrorCode.INVALID_ASSET),
        ):
            with self.subTest(confirmed=confirmed):
                with expect_core_error(self, error_code):
                    Asset(
                        **fields,
                        confirmed_stream_ids=confirmed,
                    )

    def test_asset_requires_at_least_one_stream(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_ASSET):
            Asset(
                id="asset-1",
                name="Empty",
                semantic_media_target=make_target(),
                streams=(),
            )

    def test_asset_rejects_duplicate_stream_ids(self) -> None:
        duplicate_id_streams = (
            VideoStream(id="stream-0"),
            AudioStream(id="stream-0"),
        )
        with expect_core_error(self, ErrorCode.DUPLICATE_ID):
            Asset(
                id="asset-1",
                name="Duplicate",
                semantic_media_target=make_target(),
                streams=duplicate_id_streams,
            )

    def test_asset_rejects_non_stream_values(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_ASSET):
            Asset(
                id="asset-1",
                name="Invalid",
                semantic_media_target=make_target(),
                streams=(object(),),  # type: ignore[arg-type]
            )

    def test_asset_validates_id_name_and_target(self) -> None:
        valid_stream = VideoStream(id="video-0")
        invalid_cases = (
            (
                {"id": "", "name": "Camera", "semantic_media_target": make_target()},
                ErrorCode.INVALID_ID,
            ),
            (
                {"id": "asset-1", "name": 1, "semantic_media_target": make_target()},
                ErrorCode.INVALID_ASSET,
            ),
            (
                {"id": "asset-1", "name": "Camera", "semantic_media_target": object()},
                ErrorCode.INVALID_ASSET,
            ),
        )
        for fields, error_code in invalid_cases:
            with self.subTest(fields=fields):
                with expect_core_error(self, error_code):
                    Asset(streams=(valid_stream,), **fields)  # type: ignore[arg-type]


class AssetQueryContractTests(TestCase):
    def test_get_stream_returns_stream_by_id(self) -> None:
        streams = make_streams()
        asset = Asset(
            id="asset-1",
            name="Camera A",
            semantic_media_target=make_target(),
            streams=streams,
        )
        self.assertIs(asset.get_stream("video-0"), asset.streams[0])
        self.assertIs(asset.get_stream("audio-0"), asset.streams[1])

    def test_get_stream_rejects_missing_id(self) -> None:
        asset = Asset(
            id="asset-1",
            name="Camera A",
            semantic_media_target=make_target(),
            streams=make_streams(),
        )
        with expect_core_error(self, ErrorCode.ENTITY_NOT_FOUND):
            asset.get_stream("missing")


class AssetMetadataContractTests(TestCase):
    def test_metadata_is_copied_and_exposed_as_snapshot(self) -> None:
        source = {"movix.asset": {"tags": ["camera"]}}
        asset = Asset(
            id="asset-1",
            name="Camera A",
            semantic_media_target=make_target(),
            streams=make_streams(),
            metadata=source,
        )
        source["movix.asset"]["tags"].append("changed")  # type: ignore[index,union-attr]
        self.assertEqual(asset.metadata["movix.asset"], {"tags": ["camera"]})

        view = asset.metadata
        with self.assertRaises(TypeError):
            view["movix.asset"] = {}  # type: ignore[index]

    def test_invalid_metadata_is_rejected(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_METADATA):
            Asset(
                id="asset-1",
                name="Camera A",
                semantic_media_target=make_target(),
                streams=make_streams(),
                metadata={"unscoped": {}},
            )
