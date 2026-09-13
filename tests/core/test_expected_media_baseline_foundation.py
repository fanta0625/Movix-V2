from dataclasses import FrozenInstanceError, fields
from fractions import Fraction

import pytest

from movix.core import FrameRate, StreamKind, Time, VideoDisplayTransform
from movix.core._expected_media_baseline import (
    ExpectedMediaBaseline,
    PhysicalStreamSignature,
    _ExpectedMediaBaselineValidationError,
)
from movix.core.enums import VideoFrameRateMode


def video_stream(index: int = 0) -> PhysicalStreamSignature:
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


def audio_stream(index: int = 1) -> PhysicalStreamSignature:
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


def baseline(streams: object = (video_stream(), audio_stream())) -> ExpectedMediaBaseline:
    return ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity="opaque-file-identity",
        size_bytes=48219374,
        modified_time_ns=-1,
        physical_streams=streams,  # type: ignore[arg-type]
    )


def assert_invalid(value: object, field: str, reason: str) -> None:
    assert isinstance(value, _ExpectedMediaBaselineValidationError)
    assert value.field == field
    assert value.reason == reason


def test_signature_accepts_video_audio_and_freezes_stream_collection() -> None:
    streams = [video_stream(), audio_stream()]
    value = ExpectedMediaBaseline(
            signature_kind="lightweight_file_stream.v0.1",
        file_identity=None,
        size_bytes=0,
        modified_time_ns=0,
        physical_streams=streams,
    )

    streams.clear()
    assert value.physical_streams == (video_stream(), audio_stream())
    assert isinstance(value.physical_streams, tuple)
    assert value.file_identity is None


def test_values_are_frozen_slotted_and_have_contract_field_order() -> None:
    stream = video_stream()
    value = baseline((stream,))

    assert not hasattr(stream, "__dict__")
    assert not hasattr(value, "__dict__")
    assert tuple(field.name for field in fields(PhysicalStreamSignature)) == (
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
    )
    assert tuple(field.name for field in fields(ExpectedMediaBaseline)) == (
        "signature_kind",
        "file_identity",
        "size_bytes",
        "modified_time_ns",
        "physical_streams",
    )
    with pytest.raises(FrozenInstanceError):
        stream.kind = StreamKind.AUDIO  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        value.size_bytes = 1  # type: ignore[misc]


@pytest.mark.parametrize("signature_kind", ("", "other.v0.1", None))
def test_baseline_rejects_unknown_signature_kind(signature_kind: object) -> None:
    with pytest.raises(_ExpectedMediaBaselineValidationError) as raised:
        ExpectedMediaBaseline(
            signature_kind=signature_kind,  # type: ignore[arg-type]
            file_identity=None,
            size_bytes=0,
            modified_time_ns=0,
            physical_streams=(video_stream(),),
        )
    assert_invalid(raised.value, "signature_kind", "unsupported_signature_kind")


@pytest.mark.parametrize("file_identity", ("", 1, False))
def test_baseline_rejects_empty_or_non_string_file_identity(
    file_identity: object,
) -> None:
    with pytest.raises(_ExpectedMediaBaselineValidationError) as raised:
        baseline((video_stream(),)).__class__(
            "lightweight_file_stream.v0.1",
            file_identity,  # type: ignore[arg-type]
            0,
            0,
            (video_stream(),),
        )
    assert_invalid(raised.value, "file_identity", "invalid_file_identity")


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    (
        ("size_bytes", True, "invalid_integer"),
        ("size_bytes", -1, "negative_integer"),
        ("modified_time_ns", True, "invalid_integer"),
        ("container_stream_index", -1, "negative_integer"),
        ("container_stream_index", True, "invalid_integer"),
        ("format_stream_id", False, "invalid_integer"),
        ("coded_width_pixels", 0, "non_positive_integer"),
        ("coded_height_pixels", -1, "non_positive_integer"),
        ("sample_rate", 0, "non_positive_integer"),
    ),
)
def test_baseline_rejects_integer_contract_violations(
    field: str,
    value: object,
    reason: str,
) -> None:
    if field in {"size_bytes", "modified_time_ns"}:
        kwargs = {
            "signature_kind": "lightweight_file_stream.v0.1",
            "file_identity": None,
            "size_bytes": 0,
            "modified_time_ns": 0,
            "physical_streams": (video_stream(),),
            field: value,
        }
        constructor = ExpectedMediaBaseline
    else:
        stream = video_stream()
        kwargs = {name: getattr(stream, name) for name in stream.__dataclass_fields__}
        kwargs[field] = value
        constructor = PhysicalStreamSignature
    with pytest.raises(_ExpectedMediaBaselineValidationError) as raised:
        constructor(**kwargs)  # type: ignore[arg-type]
    actual_field = field if constructor is ExpectedMediaBaseline else f"physical_stream.{field}"
    assert_invalid(raised.value, actual_field, reason)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("time_base", Fraction(0, 1)),
        ("time_base", 1),
        ("pixel_aspect_ratio", Fraction(-1, 1)),
        ("pixel_aspect_ratio", 1),
    ),
)
def test_signature_rejects_non_positive_or_non_fraction_rationals(
    field: str,
    value: object,
) -> None:
    stream = video_stream()
    kwargs = {name: getattr(stream, name) for name in stream.__dataclass_fields__}
    kwargs[field] = value
    with pytest.raises(_ExpectedMediaBaselineValidationError) as raised:
        PhysicalStreamSignature(**kwargs)  # type: ignore[arg-type]
    assert_invalid(raised.value, f"physical_stream.{field}", "invalid_positive_fraction")


@pytest.mark.parametrize(
    ("field", "value", "expected_reason"),
    (
        ("frame_rate_mode", None, "missing_video_field"),
        ("frame_rate", None, "invalid_video_frame_rate_combination"),
        ("frame_rate", FrameRate(24, 1), "invalid_video_frame_rate_combination"),
        ("display_transform", None, "missing_video_field"),
        ("coded_width_pixels", None, "missing_video_field"),
        ("coded_height_pixels", None, "missing_video_field"),
        ("pixel_aspect_ratio", None, "missing_video_field"),
        ("sample_rate", 48_000, "invalid_video_field"),
    ),
)
def test_video_field_combinations_are_strict(
    field: str,
    value: object,
    expected_reason: str,
) -> None:
    stream = video_stream()
    kwargs = {name: getattr(stream, name) for name in stream.__dataclass_fields__}
    kwargs[field] = value
    if field == "frame_rate" and value == FrameRate(24, 1):
        kwargs["frame_rate_mode"] = VideoFrameRateMode.VARIABLE
    with pytest.raises(_ExpectedMediaBaselineValidationError) as raised:
        PhysicalStreamSignature(**kwargs)  # type: ignore[arg-type]
    assert_invalid(raised.value, f"physical_stream.{field}", expected_reason)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("frame_rate_mode", VideoFrameRateMode.UNKNOWN),
        ("frame_rate", FrameRate(24, 1)),
        ("display_transform", VideoDisplayTransform()),
        ("coded_width_pixels", 1),
        ("coded_height_pixels", 1),
        ("pixel_aspect_ratio", Fraction(1, 1)),
        ("sample_rate", None),
    ),
)
def test_audio_requires_sample_rate_and_rejects_video_fields(
    field: str,
    value: object,
) -> None:
    stream = audio_stream()
    kwargs = {name: getattr(stream, name) for name in stream.__dataclass_fields__}
    kwargs[field] = value
    with pytest.raises(_ExpectedMediaBaselineValidationError) as raised:
        PhysicalStreamSignature(**kwargs)  # type: ignore[arg-type]
    expected_reason = "missing_audio_field" if field == "sample_rate" else "invalid_audio_field"
    assert_invalid(raised.value, f"physical_stream.{field}", expected_reason)


def test_baseline_rejects_empty_duplicate_and_unsorted_stream_indices() -> None:
    for streams, field, reason in (
        ((), "physical_streams", "empty_collection"),
        ((video_stream(0), video_stream(0)), "physical_streams[1].container_stream_index", "non_increasing_stream_indices"),
        ((video_stream(1), video_stream(0)), "physical_streams[1].container_stream_index", "non_increasing_stream_indices"),
    ):
        with pytest.raises(_ExpectedMediaBaselineValidationError) as raised:
            baseline(streams)
        assert_invalid(raised.value, field, reason)


def test_baseline_does_not_access_cwd_or_filesystem(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("filesystem or cwd access is forbidden")

    monkeypatch.setattr("os.getcwd", fail)
    monkeypatch.setattr("os.stat", fail)
    monkeypatch.setattr("pathlib.Path.cwd", fail)

    assert baseline((video_stream(), audio_stream())).size_bytes == 48219374
