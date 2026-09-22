"""Focused tests for the app multi-audio placement plan (Q1-A preparation)."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app.placement import (
    AudioSelectionState,
    build_placement_plan,
    stable_audio_candidates,
    validate_audio_request,
)
from movix.core import (
    Asset,
    AudioStream,
    CoreError,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._clip import ElementKind
from tests.core.support import local_media_target

_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)
_A2_OFFSET = Time.seconds(Fraction(5, 2))


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _asset() -> Asset:
    return Asset(
        "asset-1",
        "Camera",
        local_media_target("media/camera.mov"),
        (
            VideoStream(
                "stream-v",
                Time.seconds(60),
                frame_rate=FrameRate(25),
                presentation_offset=_VIDEO_OFFSET,
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(60),
                48000,
                presentation_offset=_A1_OFFSET,
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(60),
                48000,
                presentation_offset=_A2_OFFSET,
            ),
            AudioStream("stream-a3", Time.seconds(60), 48000),
        ),
        # stream-a3 is not confirmed: it must never become a candidate.
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )


def _plan(selection: AudioSelectionState, **overrides: object):
    kwargs = dict(
        asset=_asset(),
        at=_seconds(100),
        track_id="track-1",
        clip_id="clip-1",
        video_element_id="element-v",
        video_stream_id="stream-v",
        audio_element_ids={
            "stream-a1": "element-a1",
            "stream-a2": "element-a2",
            "stream-a3": "element-a3",
        },
        selection=selection,
        default_range=TimeRange(_seconds(3), _seconds(4)),
        name="Shot",
    )
    kwargs.update(overrides)
    return build_placement_plan(**kwargs)  # type: ignore[arg-type]


def test_candidates_are_confirmed_audio_streams_in_asset_order() -> None:
    assert stable_audio_candidates(_asset()) == ("stream-a1", "stream-a2")


def test_selection_order_is_stable_and_follows_asset_stream_order() -> None:
    selection = AudioSelectionState(
        selected_stream_ids=("stream-a2", "stream-a1"),
        viewed_stream_id="stream-a2",
    )

    plan = _plan(selection)

    # Participating audio follows the Asset's stream order (a1 before a2), not
    # the click order.
    assert [
        item.stream_id
        for item in plan.components
        if item.kind is ElementKind.AUDIO
    ] == ["stream-a1", "stream-a2"]
    assert plan.audio_element_ids == ("element-a1", "element-a2")
    assert plan.video_element_ids == ("element-v",)
    assert plan.primary_element_id == "element-v"


def test_viewed_stream_is_independent_from_the_selection() -> None:
    selection = AudioSelectionState(
        selected_stream_ids=("stream-a1", "stream-a2"),
        viewed_stream_id="stream-a1",
    )

    switched = selection.with_viewed_stream("stream-a2")

    assert switched.viewed_stream_id == "stream-a2"
    # The selection set is untouched by switching the viewed stream.
    assert switched.selected_stream_ids == ("stream-a1", "stream-a2")
    assert switched.projected_stream_ids(_asset()) == ("stream-a1", "stream-a2")


def test_audio_patch_off_places_no_audio_element() -> None:
    selection = AudioSelectionState(
        selected_stream_ids=("stream-a1", "stream-a2"),
        viewed_stream_id="stream-a1",
        audio_patch_enabled=False,
    )

    plan = _plan(selection)

    assert plan.audio_element_ids == ()
    assert [item.kind for item in plan.components] == [ElementKind.VIDEO]


def test_patch_off_without_a_video_component_is_rejected() -> None:
    selection = AudioSelectionState(
        selected_stream_ids=("stream-a1",),
        audio_patch_enabled=False,
    )

    with pytest.raises(CoreError) as error:
        _plan(selection, video_element_id=None, video_stream_id=None)

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_per_stream_ranges_are_used_and_the_default_is_not_copied_over() -> None:
    selection = AudioSelectionState(
        selected_stream_ids=("stream-a1", "stream-a2"),
        viewed_stream_id="stream-a2",
    )

    plan = _plan(
        selection,
        per_stream_ranges={
            ("asset-1", "stream-a2"): TimeRange(
                _seconds(Fraction(7, 2)), _seconds(Fraction(5, 2))
            )
        },
    )

    video, a1, a2 = plan.components
    # Video and a1 have no own In/Out: they use the placement default.
    assert video.asset_range == TimeRange(_seconds(3), _seconds(4))
    assert a1.asset_range == TimeRange(_seconds(3), _seconds(4))
    # a2 keeps its own In/Out; presentation_offset is carried, never applied.
    assert a2.asset_range == TimeRange(_seconds(Fraction(7, 2)), _seconds(Fraction(5, 2)))
    assert a2.presentation_offset == _A2_OFFSET
    assert a1.presentation_offset == _A1_OFFSET


def test_missing_audio_element_id_is_rejected() -> None:
    selection = AudioSelectionState(selected_stream_ids=("stream-a1", "stream-a2"))

    with pytest.raises(CoreError) as error:
        _plan(selection, audio_element_ids={"stream-a1": "element-a1"})

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_duplicate_element_ids_are_rejected() -> None:
    selection = AudioSelectionState(selected_stream_ids=("stream-a1", "stream-a2"))

    with pytest.raises(CoreError) as error:
        _plan(
            selection,
            audio_element_ids={
                "stream-a1": "element-shared",
                "stream-a2": "element-shared",
            },
        )

    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_element_ids_are_never_derived_from_stream_ids() -> None:
    selection = AudioSelectionState(selected_stream_ids=("stream-a1",))

    plan = _plan(selection)

    assert plan.audio_element_ids == ("element-a1",)
    assert "stream-a1" not in plan.audio_element_ids
    assert plan.components[1].stream_id == "stream-a1"


def test_plan_identity_is_frozen_for_retry_and_replay() -> None:
    selection = AudioSelectionState(selected_stream_ids=("stream-a1",))

    first = _plan(selection)
    again = _plan(selection)

    assert first == again
    assert first.clip_id == "clip-1"
    assert first.audio_element_ids == again.audio_element_ids


def test_unconfirmed_video_stream_is_rejected() -> None:
    selection = AudioSelectionState(selected_stream_ids=("stream-a1",))

    with pytest.raises(CoreError):
        _plan(selection, video_stream_id="stream-a3")

def test_unconfirmed_video_stream_is_rejected_even_when_a_video_stream() -> None:
    from movix.core import VideoStream

    asset = Asset(
        "asset-1",
        "Camera",
        local_media_target("media/camera.mov"),
        (
            VideoStream("stream-v", Time.seconds(60), frame_rate=FrameRate(25)),
            VideoStream("stream-v2", Time.seconds(60), frame_rate=FrameRate(25)),
        ),
        confirmed_stream_ids=("stream-v",),
    )
    selection = AudioSelectionState(audio_patch_enabled=False)

    with pytest.raises(CoreError) as error:
        build_placement_plan(
            asset=asset,
            at=_seconds(100),
            track_id="track-1",
            clip_id="clip-1",
            video_element_id="element-v",
            video_stream_id="stream-v2",
            audio_element_ids={},
            selection=selection,
            default_range=TimeRange(_seconds(0), _seconds(4)),
        )

    # A real, unconfirmed VideoStream (not an AudioStream stand-in).
    assert error.value.code is ErrorCode.INVALID_OPERATION
    assert error.value.details["reason"] == "stream_unconfirmed"


def test_valid_audio_plus_invalid_selection_rejects_the_whole_request() -> None:
    """A valid participant must not hide an invalid selection entry."""

    selection = AudioSelectionState(
        selected_stream_ids=("stream-a1", "stream-a3"),
        viewed_stream_id="stream-a1",
    )

    with pytest.raises(CoreError) as error:
        _plan(selection)

    assert error.value.code is ErrorCode.INVALID_OPERATION
    assert error.value.entity_id == "stream-a3"
    assert error.value.details["reason"] == "stream_unconfirmed"


def test_request_validation_rejects_unknown_wrong_type_and_duplicates() -> None:
    asset = _asset()

    with pytest.raises(CoreError) as unknown:
        validate_audio_request(asset, ("stream-missing",))
    assert unknown.value.code is ErrorCode.ENTITY_NOT_FOUND

    with pytest.raises(CoreError) as wrong_type:
        validate_audio_request(asset, ("stream-v",))
    assert wrong_type.value.code is ErrorCode.TRACK_TYPE_MISMATCH

    with pytest.raises(CoreError) as duplicate:
        validate_audio_request(asset, ("stream-a1", "stream-a1"))
    assert duplicate.value.code is ErrorCode.DUPLICATE_ID

    # The same request through the plan builder rejects too.
    with pytest.raises(CoreError) as plan_unknown:
        _plan(AudioSelectionState(selected_stream_ids=("stream-missing",)))
    assert plan_unknown.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_patch_off_keeps_behaviour_and_skips_request_validation() -> None:
    selection = AudioSelectionState(
        selected_stream_ids=("stream-a1", "stream-missing"),
        audio_patch_enabled=False,
    )

    plan = _plan(selection)

    assert plan.audio_element_ids == ()
