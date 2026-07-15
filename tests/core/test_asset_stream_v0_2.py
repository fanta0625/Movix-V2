from dataclasses import FrozenInstanceError

import pytest

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
    FrameRate,
    StreamKind,
    Time,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)


def test_container_stream_binding_is_an_immutable_domain_value() -> None:
    binding = ContainerStreamBinding(
        container_stream_index=3,
        kind=StreamKind.VIDEO,
        format_stream_id=17,
    )

    assert binding.container_stream_index == 3
    assert binding.kind is StreamKind.VIDEO
    assert binding.format_stream_id == 17
    with pytest.raises(FrozenInstanceError):
        binding.container_stream_index = 4  # type: ignore[misc]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("container_stream_index", -1),
        ("container_stream_index", True),
        ("container_stream_index", 1.0),
        ("kind", "video"),
        ("format_stream_id", True),
        ("format_stream_id", "1"),
    ],
)
def test_container_stream_binding_rejects_invalid_fields(
    field: str, value: object
) -> None:
    values: dict[str, object] = {
        "container_stream_index": 0,
        "kind": StreamKind.VIDEO,
        "format_stream_id": None,
    }
    values[field] = value

    with pytest.raises(CoreError) as raised:
        ContainerStreamBinding(**values)  # type: ignore[arg-type]

    assert raised.value.code is ErrorCode.INVALID_STREAM_BINDING


def test_stream_binding_kind_must_match_the_core_stream_kind() -> None:
    video_binding = ContainerStreamBinding(0, StreamKind.VIDEO)
    audio_binding = ContainerStreamBinding(1, StreamKind.AUDIO)

    with pytest.raises(CoreError) as video_error:
        VideoStream(id="video-0", binding=audio_binding)
    with pytest.raises(CoreError) as audio_error:
        AudioStream(id="audio-0", binding=video_binding)

    assert video_error.value.code is ErrorCode.INVALID_STREAM_BINDING
    assert audio_error.value.code is ErrorCode.INVALID_STREAM_BINDING


def test_presentation_offset_is_independent_from_optional_binding() -> None:
    unbound = AudioStream(
        id="audio-unbound",
        presentation_offset=Time(1, 100),
    )
    bound = VideoStream(
        id="video-bound",
        presentation_offset=Time(2, 100),
        binding=ContainerStreamBinding(4, StreamKind.VIDEO),
    )

    assert unbound.binding is None
    assert unbound.presentation_offset == Time(1, 100)
    assert bound.binding == ContainerStreamBinding(4, StreamKind.VIDEO)
    assert bound.presentation_offset == Time(2, 100)


@pytest.mark.parametrize("value", [None, Time.seconds(-1), 0])
def test_stream_rejects_invalid_presentation_offset(value: object) -> None:
    with pytest.raises(CoreError) as raised:
        VideoStream(id="video-0", presentation_offset=value)  # type: ignore[arg-type]

    assert raised.value.code is ErrorCode.INVALID_TIME


def test_video_frame_rate_mode_uses_compatible_constructor_defaults() -> None:
    constant = VideoStream(
        "video-constant",
        Time.seconds(10),
        FrameRate(25, 1),
        {"movix.test": {"legacy_positional_metadata": True}},
    )
    unknown = VideoStream(id="video-unknown")

    assert constant.frame_rate_mode is VideoFrameRateMode.CONSTANT
    assert constant.frame_rate == FrameRate(25, 1)
    assert unknown.frame_rate_mode is VideoFrameRateMode.UNKNOWN
    assert unknown.frame_rate is None


@pytest.mark.parametrize(
    ("mode", "frame_rate"),
    [
        (VideoFrameRateMode.CONSTANT, None),
        (VideoFrameRateMode.VARIABLE, FrameRate(25, 1)),
        (VideoFrameRateMode.UNKNOWN, FrameRate(25, 1)),
        ("constant", FrameRate(25, 1)),
    ],
)
def test_video_frame_rate_mode_rejects_inconsistent_states(
    mode: object, frame_rate: FrameRate | None
) -> None:
    with pytest.raises(CoreError) as raised:
        VideoStream(
            id="video-0",
            frame_rate=frame_rate,
            frame_rate_mode=mode,  # type: ignore[arg-type]
        )

    assert raised.value.code is ErrorCode.INVALID_TIME


def test_variable_video_and_display_transform_are_explicit_domain_values() -> None:
    transform = VideoDisplayTransform(
        rotation_degrees_cw=270,
        mirrored_horizontally=True,
    )
    stream = VideoStream(
        id="video-vfr",
        frame_rate_mode=VideoFrameRateMode.VARIABLE,
        display_transform=transform,
    )

    assert stream.frame_rate is None
    assert stream.frame_rate_mode is VideoFrameRateMode.VARIABLE
    assert stream.display_transform is transform


@pytest.mark.parametrize(
    ("rotation", "mirrored"),
    [(45, False), (True, False), (0, 1)],
)
def test_video_display_transform_rejects_non_orthogonal_values(
    rotation: object, mirrored: object
) -> None:
    with pytest.raises(CoreError) as raised:
        VideoDisplayTransform(
            rotation_degrees_cw=rotation,  # type: ignore[arg-type]
            mirrored_horizontally=mirrored,  # type: ignore[arg-type]
        )

    assert raised.value.code is ErrorCode.UNSUPPORTED_OPERATION
