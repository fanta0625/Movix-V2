from collections import OrderedDict
from fractions import Fraction

import movix.core as core
import pytest

from movix.core import FrameRate, StreamKind, Time, VideoDisplayTransform
from movix.core._expected_media_baseline import (
    ExpectedMediaBaseline,
    PhysicalStreamSignature,
)
from movix.core._expected_media_baseline_codec import (
    _ExpectedMediaBaselineCodecError,
    decode_expected_media_baseline,
    decode_physical_stream_signature,
    encode_expected_media_baseline,
    encode_physical_stream_signature,
)
from movix.core.enums import VideoFrameRateMode


def _video(index: int = 0) -> PhysicalStreamSignature:
    return PhysicalStreamSignature(
        container_stream_index=index,
        format_stream_id=index + 1,
        kind=StreamKind.VIDEO,
        time_base=Fraction(1, 90_000),
        first_presentation_time=Time(0, 90_000),
        presentation_offset=Time(0, 90_000),
        duration=Time(900_000, 90_000),
        frame_rate_mode=VideoFrameRateMode.CONSTANT,
        frame_rate=FrameRate(30_000, 1_001),
        display_transform=VideoDisplayTransform(),
        coded_width_pixels=1_920,
        coded_height_pixels=1_080,
        pixel_aspect_ratio=Fraction(1, 1),
        sample_rate=None,
    )


def _audio(index: int = 1) -> PhysicalStreamSignature:
    return PhysicalStreamSignature(
        container_stream_index=index,
        format_stream_id=index + 1,
        kind=StreamKind.AUDIO,
        time_base=Fraction(1, 48_000),
        first_presentation_time=Time(0, 48_000),
        presentation_offset=Time(0, 48_000),
        duration=Time(480_000, 48_000),
        frame_rate_mode=None,
        frame_rate=None,
        display_transform=None,
        coded_width_pixels=None,
        coded_height_pixels=None,
        pixel_aspect_ratio=None,
        sample_rate=48_000,
    )


def _baseline() -> ExpectedMediaBaseline:
    return ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity=None,
        size_bytes=0,
        modified_time_ns=-1,
        physical_streams=(_video(), _audio()),
    )


def test_encode_uses_contract_order_and_explicit_nullable_fields() -> None:
    document = encode_expected_media_baseline(_baseline())

    assert list(document) == [
        "signature_kind",
        "file_identity",
        "size_bytes",
        "modified_time_ns",
        "physical_streams",
    ]
    assert list(document["physical_streams"][0]) == [
        "container_stream_index",
        "format_stream_id",
        "kind",
        "time_base",
        "first_presentation_time",
        "presentation_offset",
        "duration",
        "frame_rate_mode",
        "frame_rate",
        "display_transform",
        "coded_width_pixels",
        "coded_height_pixels",
        "pixel_aspect_ratio",
        "sample_rate",
        "channel_count",
    ]
    assert document["file_identity"] is None
    assert document["physical_streams"][0]["sample_rate"] is None
    assert document["physical_streams"][1]["frame_rate"] is None


def test_encode_decode_and_decode_canonical_encode_are_stable() -> None:
    document = encode_expected_media_baseline(_baseline())
    decoded = decode_expected_media_baseline(document)

    assert decoded == _baseline()
    assert encode_expected_media_baseline(decoded) == document


def test_decode_accepts_mapping_and_rejects_noncanonical_rational() -> None:
    document = encode_expected_media_baseline(_baseline())
    document["physical_streams"][0]["time_base"] = {
        "numerator": 2,
        "denominator": 2,
    }

    with pytest.raises(_ExpectedMediaBaselineCodecError) as raised:
        decode_expected_media_baseline(document)

    assert raised.value.field == "physical_streams[0].time_base"
    assert raised.value.reason == "non_canonical_rational"


@pytest.mark.parametrize(
    ("mutate", "field", "reason"),
    (
        (lambda value: value.pop("size_bytes"), "size_bytes", "missing_field"),
        (lambda value: value.__setitem__("future", True), "future", "unknown_field"),
        (lambda value: value.__setitem__("size_bytes", True), "size_bytes", "invalid_type"),
        (lambda value: value.__setitem__("signature_kind", "future.v0.1"), "signature_kind", "unsupported_signature_kind"),
    ),
)
def test_decode_rejects_closed_document_shapes(
    mutate: object, field: str, reason: str
) -> None:
    document = encode_expected_media_baseline(_baseline())
    mutate(document)  # type: ignore[operator]

    with pytest.raises(_ExpectedMediaBaselineCodecError) as raised:
        decode_expected_media_baseline(document)

    assert raised.value.field == field
    assert raised.value.reason == reason


def test_decode_rejects_bool_as_integer_and_unsorted_streams() -> None:
    document = encode_expected_media_baseline(_baseline())
    document["size_bytes"] = True
    with pytest.raises(_ExpectedMediaBaselineCodecError) as raised:
        decode_expected_media_baseline(document)
    assert raised.value.field == "size_bytes"
    assert raised.value.reason == "invalid_type"

    document = encode_expected_media_baseline(_baseline())
    document["physical_streams"] = [
        document["physical_streams"][1],
        document["physical_streams"][0],
    ]
    with pytest.raises(_ExpectedMediaBaselineCodecError) as raised:
        decode_expected_media_baseline(document)
    assert raised.value.field == "physical_streams[1].container_stream_index"
    assert raised.value.reason == "non_increasing_stream_indices"


def test_stream_codec_is_structured_and_model_errors_are_typed() -> None:
    stream_document = encode_physical_stream_signature(_audio())
    assert decode_physical_stream_signature(stream_document) == _audio()

    stream_document["sample_rate"] = 0
    with pytest.raises(_ExpectedMediaBaselineCodecError) as raised:
        decode_physical_stream_signature(stream_document)
    assert raised.value.field == "physical_stream.sample_rate"
    assert raised.value.reason == "non_positive_integer"


def test_channel_count_must_be_present_and_explicit_null_is_unknown() -> None:
    document = encode_physical_stream_signature(_audio())
    assert "channel_count" in document
    assert document["channel_count"] is None
    assert decode_physical_stream_signature(document) == _audio()

    document.pop("channel_count")
    with pytest.raises(_ExpectedMediaBaselineCodecError) as raised:
        decode_physical_stream_signature(document)
    assert raised.value.field == "physical_stream.channel_count"
    assert raised.value.reason == "missing_field"

    document["channel_count"] = 2
    assert decode_physical_stream_signature(document).channel_count == 2


def test_codec_does_not_parse_json_or_change_public_core_surface() -> None:
    document = OrderedDict(encode_expected_media_baseline(_baseline()))
    assert decode_expected_media_baseline(document) == _baseline()
    assert "ExpectedMediaBaseline" in core.__all__
    assert "PhysicalStreamSignature" in core.__all__
