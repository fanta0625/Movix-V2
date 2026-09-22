"""Focused tests for session-driven composite placement resolution (Q1-A).

These cover the consumer-preparation side of Q1-A: the ordered audio
multi-selection lives in the existing ``TargetPatchSession`` owner, and
``movix.app.placement`` derives a frozen placement plan from it
(per-stream In/Out, AUDIO patch toggle, whole-request rejection, frozen IDs).

Range policy (``TE-REQ-047``, existing owner): each participant keeps its own
Source In/Out; only a stream that lacks one consumes
``SourceAvailability.effective_range``. When every participant has its own legal
range, no common intersection is required. Core ``assemble_clip`` +
``validate_clip_media_bindings`` own the container union and the per-element
stream-local ranges.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app.placement import (
    placement_audio_selection,
    presentation_ranges_for_asset,
    resolve_placement_plan,
)
from movix.app.source_range import SourceRange, SourceRangeSession
from movix.app.target_patch import (
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    TargetPatchSession,
    TargetTrackView,
)
from movix.core import (
    Asset,
    AudioStream,
    CoreError,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import (
    ElementKind,
    validate_clip_media_bindings,
)
from movix.core._placement import assemble_clip
from tests.core.support import local_media_target


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _range(start: str | int | Fraction, duration: str | int | Fraction) -> TimeRange:
    return TimeRange(_seconds(start), _seconds(duration))


# The one available presentation window shared by every stream in the shared
# Asset below. It is inside each stream's real [offset, offset + duration).
_WINDOW = _range(2, 58)  # [2s, 60s)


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
                presentation_offset=Time.zero(),
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(60),
                48000,
                presentation_offset=Time.seconds(1),
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(60),
                48000,
                presentation_offset=Time.seconds(2),
            ),
            AudioStream("stream-a3", Time.seconds(60), 48000),
        ),
        # stream-a3 is not confirmed: it must never participate.
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )


def _availability(
    *,
    source_range: TimeRange | None = None,
    windows: dict[str, TimeRange] | None = None,
) -> SourceAvailability:
    resolved = windows or {
        "stream-v": _WINDOW,
        "stream-a1": _WINDOW,
        "stream-a2": _WINDOW,
    }
    starts = [item.start for item in resolved.values()]
    ends = [item.end for item in resolved.values()]
    common_start = max(starts)
    common_end = min(ends)
    common = (
        TimeRange.from_start_end(common_start, common_end)
        if common_end > common_start
        else None
    )
    return SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("stream-v",), None, True),
            SourceComponent(
                PatchComponent.AUDIO, ("stream-a1", "stream-a2"), None, True
            ),
        ),
        common_range=common,
        source_range=source_range,
        stream_ranges=tuple(resolved.items()),
    )


def _session() -> TargetPatchSession:
    session = TargetPatchSession()
    session.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-v",
        stream_id="stream-v",
    )
    session.set_patch(
        "asset-1",
        PatchComponent.AUDIO,
        enabled=True,
        target_track_id="track-a",
        stream_id="stream-a1",
    )
    return session


def _plan(
    session: TargetPatchSession,
    *,
    asset: Asset | None = None,
    availability: SourceAvailability | None = None,
    range_session: SourceRangeSession | None = None,
    audio_element_ids: dict[str, str] | None = None,
    video_element_id: str | None = "element-v",
):
    return resolve_placement_plan(
        session=session,
        asset=asset if asset is not None else _asset(),
        availability=(
            availability if availability is not None else _availability()
        ),
        range_session=(
            range_session if range_session is not None else SourceRangeSession()
        ),
        at=_seconds(100),
        track_id="track-v",
        clip_id="clip-1",
        video_element_id=video_element_id,
        audio_element_ids=(
            audio_element_ids
            if audio_element_ids is not None
            else {"stream-a1": "element-a1", "stream-a2": "element-a2"}
        ),
        name="Shot",
    )


def _assemble(plan, *, asset: Asset | None = None):
    """Run the frozen plan through Core assembly and media binding validation."""

    resolved_asset = asset if asset is not None else _asset()
    clip = assemble_clip(
        clip_id=plan.clip_id,
        name=plan.name,
        at=plan.at,
        components=plan.components,
        primary_element_id=plan.primary_element_id,
    )
    validate_clip_media_bindings(
        clip,
        timeline_id="timeline-1",
        edit_rate=FrameRate(25),
        assets={resolved_asset.id: resolved_asset},
    )
    return clip


# ---------------------------------------------------------------------------
# Selection snapshot from the single Source patch owner
# ---------------------------------------------------------------------------


def test_placement_selection_defaults_to_the_patch_single_stream() -> None:
    selection = placement_audio_selection(_session(), "asset-1", _availability())

    assert selection.audio_patch_enabled is True
    assert selection.selected_stream_ids == ("stream-a1",)
    assert selection.viewed_stream_id is None


def test_placement_selection_uses_the_explicit_ordered_multi_selection() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a2", "stream-a1"))
    session.set_viewed_audio_stream("asset-1", "stream-a2")

    selection = placement_audio_selection(session, "asset-1", _availability())

    assert selection.selected_stream_ids == ("stream-a2", "stream-a1")
    assert selection.viewed_stream_id == "stream-a2"
    # The plan orders participants by the Asset's stable candidate order.
    assert selection.projected_stream_ids(_asset()) == (
        "stream-a1",
        "stream-a2",
    )


def test_placement_selection_is_empty_when_audio_patch_is_disabled() -> None:
    session = TargetPatchSession()
    session.set_audio_selection("asset-1", ("stream-a1",))
    session.set_patch("asset-1", PatchComponent.AUDIO, enabled=False)

    selection = placement_audio_selection(session, "asset-1", _availability())

    assert selection.audio_patch_enabled is False
    assert selection.resolve_participating_streams(_asset()) == ()


def test_switching_the_viewed_stream_keeps_the_placement_selection() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))

    before = placement_audio_selection(session, "asset-1", _availability())
    session.set_viewed_audio_stream("asset-1", "stream-a2")
    after = placement_audio_selection(session, "asset-1", _availability())

    assert before.selected_stream_ids == ("stream-a1", "stream-a2")
    assert after.selected_stream_ids == ("stream-a1", "stream-a2")
    assert after.viewed_stream_id == "stream-a2"


# ---------------------------------------------------------------------------
# Resolved plan: default single-stream path
# ---------------------------------------------------------------------------


def test_resolve_plan_defaults_to_a_single_audio_component() -> None:
    plan = _plan(_session())

    assert [item.kind for item in plan.components] == [
        ElementKind.VIDEO,
        ElementKind.AUDIO,
    ]
    assert plan.audio_element_ids == ("element-a1",)
    # No own In/Out: both components use the placement default range.
    assert plan.components[0].asset_range == _WINDOW
    assert plan.components[1].asset_range == _WINDOW

    clip = _assemble(plan)
    assert clip.timeline_range == _range(100, 58)
    video, audio = clip.elements
    assert video.clip_range == _range(0, 58)
    assert audio.clip_range == _range(0, 58)
    assert video.source_range == _range(2, 58)
    assert audio.source_range == _range(1, 58)


def test_no_per_stream_ranges_matches_existing_single_stream_path() -> None:
    """Value-for-value with the existing ``evaluate`` effective range."""

    session = _session()
    availability = _availability()
    tracks = (
        TargetTrackView("track-v", TrackKind.MEDIA, 0, False),
        TargetTrackView("track-a", TrackKind.MEDIA, 1, False),
    )
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.is_ready is True
    assert evaluation.effective_range == _WINDOW

    plan = _plan(session, availability=availability)

    assert plan.components[0].asset_range == evaluation.effective_range
    assert plan.components[1].asset_range == evaluation.effective_range

    clip = _assemble(plan)
    assert clip.timeline_range == TimeRange(
        _seconds(100), evaluation.effective_range.duration
    )


def test_resolve_plan_places_selected_audio_in_stable_order() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a2", "stream-a1"))

    plan = _plan(session)

    assert [
        item.stream_id for item in plan.components if item.kind is ElementKind.AUDIO
    ] == ["stream-a1", "stream-a2"]
    assert plan.audio_element_ids == ("element-a1", "element-a2")


# ---------------------------------------------------------------------------
# Resolved plan: per-stream In/Out and default interaction
# ---------------------------------------------------------------------------


def test_resolve_plan_uses_each_streams_own_in_out() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))
    ranges = SourceRangeSession()
    ranges.set_range(
        "asset-1",
        "stream-a2",
        SourceRange.from_points(_seconds(10), _seconds(12)),
    )

    plan = _plan(session, range_session=ranges)

    video, a1, a2 = plan.components
    # Video and a1 have no own range: they use the default.
    assert video.asset_range == _WINDOW
    assert a1.asset_range == _WINDOW
    # a2 keeps its own In/Out; presentation_offset is carried, never applied.
    assert a2.asset_range == _range(10, 2)

    clip = _assemble(plan)
    video_el, a1_el, a2_el = clip.elements
    assert video_el.source_range == _range(2, 58)
    assert a1_el.source_range == _range(1, 58)
    assert a2_el.source_range == _range(8, 2)
    # Container union of [2, 60) and [10, 12) is [2, 60).
    assert clip.timeline_range == _range(100, 58)
    assert a2_el.clip_range == _range(8, 2)


def test_one_own_range_and_one_default_range() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))
    ranges = SourceRangeSession()
    ranges.set_range(
        "asset-1",
        "stream-a2",
        SourceRange.from_points(_seconds(4), _seconds(6)),
    )

    plan = _plan(session, range_session=ranges)

    assert plan.components[0].asset_range == _WINDOW
    assert plan.components[1].asset_range == _WINDOW
    assert plan.components[2].asset_range == _range(4, 2)

    clip = _assemble(plan)
    assert clip.timeline_range == _range(100, 58)


def test_disjoint_available_windows_with_own_ranges_succeed() -> None:
    """No common intersection is required when every participant has own range."""

    asset = Asset(
        "asset-1",
        "Mic",
        local_media_target("media/mic.wav"),
        (
            AudioStream(
                "stream-a1",
                Time.seconds(10),
                48000,
                presentation_offset=Time.zero(),
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(10),
                48000,
                presentation_offset=Time.seconds(20),
            ),
        ),
        confirmed_stream_ids=("stream-a1", "stream-a2"),
    )
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(
                PatchComponent.AUDIO, ("stream-a1", "stream-a2"), None, True
            ),
        ),
        common_range=None,
        stream_ranges=(
            ("stream-a1", _range(0, 10)),
            ("stream-a2", _range(20, 10)),
        ),
    )
    session = TargetPatchSession()
    session.set_patch(
        "asset-1",
        PatchComponent.AUDIO,
        enabled=True,
        target_track_id="track-a",
        stream_id="stream-a1",
    )
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))
    ranges = SourceRangeSession()
    ranges.set_range(
        "asset-1", "stream-a1", SourceRange.from_points(_seconds(2), _seconds(5))
    )
    ranges.set_range(
        "asset-1", "stream-a2", SourceRange.from_points(_seconds(22), _seconds(24))
    )

    plan = resolve_placement_plan(
        session=session,
        asset=asset,
        availability=availability,
        range_session=ranges,
        at=_seconds(100),
        track_id="track-a",
        clip_id="clip-1",
        video_element_id=None,
        audio_element_ids={
            "stream-a1": "element-a1",
            "stream-a2": "element-a2",
        },
        name="Mix",
    )

    clip = _assemble(plan, asset=asset)

    # Union [2, 24) at 100s; each element keeps its own offset and source range.
    assert clip.timeline_range == _range(100, 22)
    a1, a2 = clip.elements
    assert a1.clip_range == _range(0, 3)
    assert a2.clip_range == _range(20, 2)
    assert a1.source_range == _range(2, 3)
    assert a2.source_range == _range(2, 2)


def test_resolve_plan_honours_an_explicit_source_range() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1",))
    explicit = _range(4, 3)

    plan = _plan(session, availability=_availability(source_range=explicit))

    assert plan.components[0].asset_range == explicit
    assert plan.components[1].asset_range == explicit


# ---------------------------------------------------------------------------
# Rejections
# ---------------------------------------------------------------------------


def test_out_of_bounds_own_range_is_rejected_whole() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1",))
    ranges = SourceRangeSession()
    # stream-a1 offset 1s, duration 60s -> available [1s, 61s); [70s, 72s) is
    # beyond the stream duration, so Core must reject, not fall back to default.
    ranges.set_range(
        "asset-1", "stream-a1", SourceRange.from_points(_seconds(70), _seconds(72))
    )

    plan = _plan(session, range_session=ranges)

    with pytest.raises(CoreError) as error:
        _assemble(plan)

    assert error.value.code is ErrorCode.SOURCE_OUT_OF_BOUNDS


def test_resolve_plan_rejects_an_invalid_selection_whole() -> None:
    session = _session()
    # stream-a1 is valid, stream-a3 is unconfirmed: the whole request rejects.
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a3"))

    with pytest.raises(CoreError) as error:
        _plan(session)

    assert error.value.code is ErrorCode.INVALID_OPERATION
    assert error.value.entity_id == "stream-a3"
    assert error.value.details["reason"] == "stream_unconfirmed"


def test_resolve_plan_with_audio_patch_disabled_places_video_only() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))
    session.set_patch("asset-1", PatchComponent.AUDIO, enabled=False)

    plan = _plan(session)

    assert plan.audio_element_ids == ()
    assert [item.kind for item in plan.components] == [ElementKind.VIDEO]


def test_resolve_plan_with_no_participants_is_rejected() -> None:
    session = TargetPatchSession()
    session.set_patch("asset-1", PatchComponent.VIDEO, enabled=False)
    session.set_patch("asset-1", PatchComponent.AUDIO, enabled=False)

    with pytest.raises(CoreError) as error:
        _plan(session, video_element_id=None)

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_resolve_plan_without_a_video_patch_places_audio_only() -> None:
    session = TargetPatchSession()
    session.set_patch(
        "asset-1",
        PatchComponent.AUDIO,
        enabled=True,
        target_track_id="track-a",
        stream_id="stream-a1",
    )

    plan = _plan(session, video_element_id=None)

    assert plan.video_element_ids == ()
    assert plan.audio_element_ids == ("element-a1",)
    assert plan.primary_element_id == "element-a1"


def test_resolve_plan_rejects_a_missing_audio_element_id() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))

    with pytest.raises(CoreError) as error:
        _plan(session, audio_element_ids={"stream-a1": "element-a1"})

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_resolve_plan_freezes_identity_for_retry_and_replay() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))

    first = _plan(session)
    again = _plan(session)

    assert first == again
    assert first.clip_id == "clip-1"
    assert first.audio_element_ids == ("element-a1", "element-a2")
    assert first.primary_element_id == "element-v"


def test_presentation_ranges_for_asset_reads_only_that_asset() -> None:
    ranges = SourceRangeSession()
    ranges.set_range(
        "asset-1",
        "stream-a1",
        SourceRange.from_points(_seconds(3), _seconds(7)),
    )
    ranges.set_range(
        "asset-2",
        "stream-a1",
        SourceRange.from_points(_seconds(1), _seconds(2)),
    )

    result = presentation_ranges_for_asset(ranges, "asset-1")

    assert result == {("asset-1", "stream-a1"): _range(3, 4)}


# ---------------------------------------------------------------------------
# View action vs. placement selection (Q1-A independence)
# ---------------------------------------------------------------------------


def test_viewing_another_stream_keeps_the_default_placement_stream() -> None:
    """A view action must not change the default stream the placement uses."""

    session = _session()
    session.set_viewed_audio_stream("asset-1", "stream-a2")

    selection = placement_audio_selection(session, "asset-1", _availability())

    assert selection.viewed_stream_id == "stream-a2"
    assert selection.selected_stream_ids == ("stream-a1",)

    plan = _plan(session)

    assert plan.audio_element_ids == ("element-a1",)
    assert plan.video_element_ids == ("element-v",)


def test_checking_a_second_stream_extends_the_selection_without_moving_the_view() -> None:
    session = _session()
    session.set_viewed_audio_stream("asset-1", "stream-a2")

    session.toggle_audio_selection(
        "asset-1", "stream-a2", default=("stream-a1",)
    )

    selection = placement_audio_selection(session, "asset-1", _availability())

    assert selection.selected_stream_ids == ("stream-a1", "stream-a2")
    assert selection.viewed_stream_id == "stream-a2"


def test_disabling_and_reenabling_the_audio_patch_restores_the_selection() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))

    session.disable_patch("asset-1", PatchComponent.AUDIO)
    disabled = placement_audio_selection(session, "asset-1", _availability())
    assert disabled.audio_patch_enabled is False
    assert disabled.resolve_participating_streams(_asset()) == ()

    session.enable_patch("asset-1", PatchComponent.AUDIO, target_track_id="track-a")

    restored = placement_audio_selection(session, "asset-1", _availability())
    assert restored.audio_patch_enabled is True
    assert restored.selected_stream_ids == ("stream-a1", "stream-a2")


def test_viewed_streams_in_out_is_written_to_its_own_stream() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))
    session.set_viewed_audio_stream("asset-1", "stream-a2")
    ranges = SourceRangeSession()
    # The viewed stream's In/Out lands on stream-a2, never on stream-a1.
    ranges.set_range(
        "asset-1", "stream-a2", SourceRange.from_points(_seconds(4), _seconds(6))
    )

    plan = _plan(session, range_session=ranges)

    video, a1, a2 = plan.components
    assert a1.asset_range == _WINDOW
    assert a2.asset_range == _range(4, 2)
