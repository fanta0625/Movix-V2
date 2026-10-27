"""Core Clip time-map tests: constant positive speed and freeze (``TE-UC-*``).

Owner: ``tests.core``. These tests pin the Core-owned invariants of the
``time_map`` model that every consumer (editing, Program, media sampling,
Preview and Export) relies on: the program/source duration rule, the freeze
frame identity, the exact 1x round trip, whole-edit-frame flooring and the
structural propagation through split / trim / slip / copy.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    Clip,
    ClipCompositing,
    MediaPathFlavor,
    ProjectDocumentContext,
    clip_played_source_duration,
    ClipConstantSpeed,
    ClipFreeze,
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    MAX_CLIP_SPEED,
    MIN_CLIP_SPEED,
    Time,
    TimeRange,
    VideoElement,
)
from movix.core._clip_codec import clip_document, parse_clip
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.core._clip_edit import (
    copy_clip,
    slip_clip,
    split_clip,
    trim_clip_end,
    trim_clip_start,
)
from tests.core.support import make_av_clip_scenario

_RATE = FrameRate(25)


def _frames(count: int) -> Time:
    return Time.frames(count, _RATE)


def _clip(project, clip_id: str = "clip-video-left"):
    return project.timeline.get_clip(clip_id)


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


def test_constant_speed_rejects_unsupported_and_non_exact_values() -> None:
    for value in (Fraction(0), Fraction(-1), MIN_CLIP_SPEED / 2,
                  MAX_CLIP_SPEED * 2):
        with pytest.raises(CoreError) as error:
            ClipConstantSpeed(value)
        assert error.value.code is ErrorCode.INVALID_CLIP_SPEED

    with pytest.raises(CoreError) as error:
        ClipConstantSpeed(2.0)  # type: ignore[arg-type]
    assert error.value.code is ErrorCode.INVALID_CLIP_SPEED


def test_identity_speed_is_stored_as_no_time_map() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)

    assert _clip(project).time_map is None

    doubled = editor.set_clip_speed("clip-video-left", Fraction(2))

    assert isinstance(doubled.time_map, ClipConstantSpeed)
    assert doubled.speed == 2
    project.validate()


def test_speed_scales_program_and_source_windows_exactly() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    before = _clip(project)

    doubled = editor.set_clip_speed("clip-video-left", Fraction(2))

    assert doubled.timeline_range.duration == _frames(50)
    for original, updated in zip(before.elements, doubled.elements):
        assert updated.source_range == original.source_range
        assert updated.clip_range.duration == _frames(50)
    project.validate()


def test_source_window_rule_is_enforced_for_a_speed_clip() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    doubled = project.edit_timeline(scenario.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(2)
    )
    element = doubled.elements[0]
    wrong = VideoElement(
        element.id,
        element.asset_id,
        element.stream_id,
        TimeRange(element.source_range.start, _frames(100)),
        TimeRange(element.source_range.start, _frames(60)),
        element.conform,
    )

    with pytest.raises(CoreError) as error:
        Clip(
            doubled.id,
            doubled.name,
            doubled.timeline_range,
            (wrong,),
            primary_element_id=wrong.id,
            compositing=doubled.compositing,
            time_map=doubled.time_map,
        )

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE


# ---------------------------------------------------------------------------
# Set speed
# ---------------------------------------------------------------------------


def test_retained_tail_is_bounded_by_one_mapped_edit_frame() -> None:
    """A document cannot keep arbitrarily much unplayed material at a speed."""

    scenario = make_av_clip_scenario()
    project = scenario.project
    doubled = project.edit_timeline(scenario.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(2)
    )
    element = doubled.video_elements[0]
    # 50 program frames at 2x = 100 played source frames; the real fixture keeps
    # exactly the 101st frame as the allowed tail. Widening it to 110 frames is
    # more than one mapped edit frame and must be rejected.
    oversized = VideoElement(
        element.id,
        element.asset_id,
        element.stream_id,
        TimeRange(element.source_range.start, _frames(110)),
        element.clip_range,
        element.conform,
    )
    oversized_clip = Clip(
        doubled.id,
        doubled.name,
        doubled.timeline_range,
        (oversized,),
        primary_element_id=oversized.id,
        compositing=doubled.compositing,
        time_map=doubled.time_map,
    )
    project2 = scenario.project
    project2.edit_timeline(project2.timeline.id).remove_clip("clip-video-left")

    # The bound is enforced by the domain validation every edit runs through, so
    # the oversized document can never be published at all.
    with pytest.raises(CoreError) as error:
        project2.edit_timeline(project2.timeline.id).insert_clip(
            scenario.video_track.id, oversized_clip
        )

    assert error.value.details["reason"] == "clip_source_tail_out_of_range"


def test_speed_round_trip_restores_the_untouched_source_window() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    before = _clip(project)
    original_sources = tuple(
        element.source_range for element in before.elements
    )

    editor = project.edit_timeline(scenario.timeline.id)
    editor.set_clip_speed("clip-video-left", Fraction(2))
    editor = project.edit_timeline(scenario.timeline.id)
    editor.set_clip_speed("clip-video-left", Fraction(1, 2))
    editor = project.edit_timeline(scenario.timeline.id)
    restored = editor.set_clip_speed("clip-video-left", Fraction(1))

    assert restored.time_map is None
    assert restored.timeline_range == before.timeline_range
    assert tuple(
        element.source_range for element in restored.elements
    ) == original_sources
    project.validate()


def test_speed_floors_program_duration_and_retains_the_tail() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    # 101 source frames -> 50.5 program frames at 2x -> 50 whole frames; the
    # unplayed remainder stays in the retained source window.
    editor.trim_clip_end("clip-video-left", _frames(101))
    editor = project.edit_timeline(scenario.timeline.id)

    doubled = editor.set_clip_speed("clip-video-left", Fraction(2))

    assert doubled.timeline_range.duration == _frames(50)
    assert doubled.elements[0].source_range.duration == _frames(101)
    project.validate()

    restored = project.edit_timeline(scenario.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(1)
    )
    assert restored.timeline_range.duration == _frames(101)
    project.validate()


def test_non_divisible_speed_round_trip_is_exact() -> None:
    """101 frames through 2x, 1/3x and back to 1x keeps every frame."""

    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    editor.trim_clip_end("clip-video-left", _frames(101))
    before = _clip(project)
    original = tuple(element.source_range for element in before.elements)

    for speed in (Fraction(2), Fraction(1, 3), Fraction(2), Fraction(3, 2)):
        project.edit_timeline(project.timeline.id).set_clip_speed(
            "clip-video-left", speed
        )
        current = _clip(project)
        assert current.speed == speed
        assert tuple(
            element.source_range for element in current.elements
        ) == original
        project.validate()

    restored = project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(1)
    )
    assert restored.time_map is None
    assert restored.timeline_range == before.timeline_range
    assert tuple(
        element.source_range for element in restored.elements
    ) == original
    project.validate()


def test_linked_audio_keeps_the_same_retained_window() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    editor.trim_clip_end("clip-video-left", _frames(101))

    doubled = project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(2)
    )
    assert [element.source_range.duration for element in doubled.elements] == [
        _frames(101),
        _frames(101),
    ]
    assert [element.clip_range.duration for element in doubled.elements] == [
        _frames(50),
        _frames(50),
    ]
    # The played window of every member is the same, so A/V stay aligned.
    for element in doubled.elements:
        assert clip_played_source_duration(
            doubled.time_map, element.clip_range.duration
        ) == _frames(100)
    project.validate()


def test_speed_then_save_reopen_then_1x_restores_every_frame() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    editor.trim_clip_end("clip-video-left", _frames(101))
    project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(2)
    )

    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/project/edit.movix"
    )
    payload = project_to_bytes(project, target_context=context)
    reopened = project_from_bytes(payload, source_context=context)
    assert reopened.timeline.get_clip("clip-video-left").speed == 2

    reopened.validate()
    restored = reopened.edit_timeline(reopened.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(1)
    )
    assert restored.timeline_range.duration == _frames(101)
    reopened.validate()


def test_speed_rejects_locked_track_and_freeze_clips() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    editor.set_track_locked(scenario.video_track.id, True)

    editor = project.edit_timeline(scenario.timeline.id)
    with pytest.raises(CoreError) as error:
        editor.set_clip_speed("clip-video-left", Fraction(2))
    assert error.value.code is ErrorCode.TRACK_LOCKED

    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    freeze = editor.create_freeze_frame(
        "clip-video-left",
        _frames(10),
        _frames(25),
        new_clip_id="clip-freeze",
        new_element_id="element-freeze",
        right_clip_id="clip-right",
        new_right_element_ids=("element-v-right", "element-a-right"),
    )
    editor = project.edit_timeline(scenario.timeline.id)
    with pytest.raises(CoreError) as error:
        editor.set_clip_speed(freeze.id, Fraction(2))
    assert error.value.code is ErrorCode.INVALID_OPERATION
    assert error.value.details["reason"] == "clip_is_freeze"


def test_speed_growth_is_rejected_when_it_would_overlap() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    clip = _clip(project)
    following = copy_clip(
        clip,
        new_clip_id="clip-following",
        new_element_ids=("element-v-following", "element-a-following"),
        start=clip.timeline_range.end,
    )
    editor.insert_clip(scenario.video_track.id, following)

    editor = project.edit_timeline(scenario.timeline.id)
    with pytest.raises(CoreError) as error:
        editor.set_clip_speed("clip-video-left", Fraction(1, 2))

    assert error.value.code is ErrorCode.CLIP_OVERLAP
    assert _clip(project).time_map is None


# ---------------------------------------------------------------------------
# Freeze
# ---------------------------------------------------------------------------


def test_freeze_names_the_exact_source_frame_and_drops_audio() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    source = _clip(project)
    video = source.video_elements[0]
    editor = project.edit_timeline(scenario.timeline.id)

    freeze = editor.create_freeze_frame(
        source.id,
        _frames(10),
        _frames(75),
        new_clip_id="clip-freeze",
        new_element_id="element-freeze",
        right_clip_id="clip-right",
        new_right_element_ids=("element-v-right", "element-a-right"),
    )

    assert freeze.time_map == ClipFreeze()
    assert freeze.timeline_range == TimeRange(_frames(10), _frames(75))
    assert freeze.elements[0].source_range == TimeRange(
        video.source_range.start + _frames(10),
        _RATE.frame_duration,
    )
    assert freeze.audio_elements == ()
    track = project.timeline.get_track(scenario.video_track.id)
    assert tuple(item.id for item in track.items) == (
        "clip-video-left",
        "clip-freeze",
        "clip-right",
    )
    left = track.get_clip("clip-video-left")
    right = track.get_clip("clip-right")
    assert left.timeline_range == TimeRange(Time.zero(), _frames(10))
    assert right.timeline_range == TimeRange(_frames(85), _frames(90))
    assert right.video_elements[0].source_range == TimeRange(
        video.source_range.start + _frames(10), _frames(90)
    )
    project.validate()


def test_freeze_shifts_only_the_target_track() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    neighbour_track = editor.add_track(
        track_id="track-a2", name="A2", kind=scenario.video_track.kind
    )
    clip = _clip(project)
    other = copy_clip(
        clip,
        new_clip_id="clip-other",
        new_element_ids=("element-v-other", "element-a-other"),
        start=_frames(200),
    )
    editor.insert_clip(neighbour_track.id, other)

    editor = project.edit_timeline(scenario.timeline.id)
    editor.create_freeze_frame(
        clip.id,
        _frames(10),
        _frames(25),
        new_clip_id="clip-freeze",
        new_element_id="element-freeze",
        right_clip_id="clip-right",
        new_right_element_ids=("element-v-right", "element-a-right"),
    )

    assert project.timeline.get_track(neighbour_track.id).items[0].timeline_range.start == _frames(200)
    project.validate()


def test_freeze_rejects_invalid_requests_without_side_effects() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    before = _clip(project)
    editor = project.edit_timeline(scenario.timeline.id)

    with pytest.raises(CoreError) as error:
        editor.create_freeze_frame(
            before.id,
            _frames(120),
            _frames(25),
            new_clip_id="clip-freeze",
            new_element_id="element-freeze",
            right_clip_id="clip-right",
            new_right_element_ids=("element-v-right", "element-a-right"),
        )
    assert error.value.details["reason"] == "freeze_frame_outside_source"

    with pytest.raises(CoreError) as error:
        editor.create_freeze_frame(
            before.id,
            _frames(10),
            Time.seconds(Fraction(1, 7)),
            new_clip_id="clip-freeze",
            new_element_id="element-freeze",
            right_clip_id="clip-right",
            new_right_element_ids=("element-v-right", "element-a-right"),
        )
    assert error.value.code is ErrorCode.FRAME_MISALIGNED

    assert _clip(project) == before
    assert len(project.timeline.clips) == 1


def test_freeze_of_a_speed_clip_derives_the_mapped_frame() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    doubled = editor.set_clip_speed("clip-video-left", Fraction(2))
    video = doubled.video_elements[0]

    editor = project.edit_timeline(scenario.timeline.id)
    freeze = editor.create_freeze_frame(
        doubled.id,
        _frames(10),
        _frames(25),
        new_clip_id="clip-freeze",
        new_element_id="element-freeze",
        right_clip_id="clip-right",
        new_right_element_ids=("element-v-right", "element-a-right"),
    )

    assert freeze.elements[0].source_range.start == (
        video.source_range.start + _frames(20)
    )
    project.validate()


# ---------------------------------------------------------------------------
# Structural propagation
# ---------------------------------------------------------------------------


def test_split_keeps_the_time_map_and_rescales_element_windows() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    doubled = editor.set_clip_speed("clip-video-left", Fraction(2))
    source = doubled.video_elements[0]

    left, right = split_clip(
        doubled,
        _frames(25),
        new_clip_id="clip-right",
        new_element_ids=("element-v-right", "element-a-right"),
    )

    assert left.time_map == doubled.time_map == right.time_map
    assert left.timeline_range.duration == _frames(25)
    assert right.timeline_range.duration == _frames(25)
    assert right.video_elements[0].source_range == TimeRange(
        source.source_range.start + _frames(50), _frames(50)
    )
    assert left.video_elements[0].source_range == TimeRange(
        source.source_range.start, _frames(50)
    )


def test_speed_clip_trim_and_slip_keep_the_mapping_consistent() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    doubled = editor.set_clip_speed("clip-video-left", Fraction(2))
    source = doubled.video_elements[0]

    trimmed = trim_clip_end(doubled, doubled.timeline_range.start + _frames(20))
    assert trimmed.time_map == doubled.time_map
    assert trimmed.video_elements[0].source_range.duration == _frames(40)

    head = trim_clip_start(doubled, doubled.timeline_range.start + _frames(10))
    assert head.video_elements[0].source_range == TimeRange(
        source.source_range.start + _frames(20), _frames(80)
    )

    slipped = slip_clip(doubled, Time.seconds(1))
    assert slipped.video_elements[0].source_range == TimeRange(
        source.source_range.start + Time.seconds(1), _frames(100)
    )
    assert slipped.timeline_range == doubled.timeline_range


def test_copy_of_a_speed_clip_keeps_the_time_map() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    doubled = editor.set_clip_speed("clip-video-left", Fraction(2))

    copy = copy_clip(
        doubled,
        new_clip_id="clip-copy",
        new_element_ids=("element-v-copy", "element-a-copy"),
        start=_frames(200),
    )

    assert copy.time_map == doubled.time_map
    assert copy.timeline_range.duration == doubled.timeline_range.duration
    project.edit_timeline(project.timeline.id).insert_clip(
        scenario.video_track.id, copy
    )
    project.validate()


def test_split_of_a_non_divisible_speed_clip_keeps_the_tail_on_the_right() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    editor.trim_clip_end("clip-video-left", _frames(101))
    doubled = project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(2)
    )
    source = doubled.video_elements[0].source_range

    left, right = split_clip(
        doubled,
        _frames(25),
        new_clip_id="clip-right",
        new_element_ids=("element-v-right", "element-a-right"),
    )

    # The left side stops exactly at the cut: it plays 25 program frames and
    # keeps no material from beyond the cut.
    assert left.video_elements[0].source_range == TimeRange(
        source.start, _frames(50)
    )
    # The right side keeps the unplayed tail so a later 1x switch is exact.
    assert right.video_elements[0].source_range == TimeRange(
        source.start + _frames(50), _frames(51)
    )

    project.edit_timeline(project.timeline.id).remove_clip("clip-video-left")
    project.edit_timeline(project.timeline.id).insert_clip(
        scenario.video_track.id, right
    )
    restored = project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-right", Fraction(1)
    )
    assert restored.timeline_range.duration == _frames(51)
    project.validate()


def test_trim_after_speed_keeps_the_retained_window_and_1x_restore() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    editor.trim_clip_end("clip-video-left", _frames(101))
    project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(2)
    )
    doubled = _clip(project)
    source = doubled.video_elements[0].source_range

    trimmed = project.edit_timeline(project.timeline.id).trim_clip_end(
        "clip-video-left", doubled.timeline_range.start + _frames(20)
    )
    assert trimmed.video_elements[0].clip_range.duration == _frames(20)
    assert trimmed.video_elements[0].source_range == TimeRange(
        source.start, _frames(41)
    )

    restored = project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(1)
    )
    assert restored.timeline_range.duration == _frames(41)
    project.validate()


def test_slip_after_speed_keeps_the_played_mapping() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    editor.trim_clip_end("clip-video-left", _frames(101))
    doubled = project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(2)
    )
    slipped = project.edit_timeline(project.timeline.id).slip_clip(
        "clip-video-left", Time.seconds(1)
    )

    element = slipped.video_elements[0]
    assert slipped.timeline_range.duration == _frames(50)
    assert element.source_range.duration == _frames(101)
    assert element.source_range.start == (
        doubled.video_elements[0].source_range.start + Time.seconds(1)
    )
    project.validate()


# ---------------------------------------------------------------------------
# Codec
# ---------------------------------------------------------------------------


def test_codec_round_trips_both_time_map_kinds() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline.id)
    doubled = editor.set_clip_speed("clip-video-left", Fraction(3, 2))

    document = clip_document(doubled)
    assert document["time_map"] == {
        "kind": "constant_speed",
        "speed": {"numerator": 3, "denominator": 2},
    }
    decoded = parse_clip(document, "clips.clip-video-left")
    assert decoded.time_map == doubled.time_map
    assert decoded.elements == doubled.elements

    editor = project.edit_timeline(scenario.timeline.id)
    freeze = editor.create_freeze_frame(
        doubled.id,
        _frames(10),
        _frames(25),
        new_clip_id="clip-freeze",
        new_element_id="element-freeze",
        right_clip_id="clip-right",
        new_right_element_ids=("element-v-right", "element-a-right"),
    )
    freeze_document = clip_document(freeze)
    assert freeze_document["time_map"] == {"kind": "freeze"}
    assert parse_clip(freeze_document, "clips.clip-freeze").time_map == ClipFreeze()


def test_codec_rejects_unknown_time_map_shape() -> None:
    scenario = make_av_clip_scenario()
    project = scenario.project
    doubled = project.edit_timeline(project.timeline.id).set_clip_speed(
        "clip-video-left", Fraction(2)
    )
    document = clip_document(doubled)

    broken = dict(document)
    broken["time_map"] = {"kind": "reverse"}
    with pytest.raises(Exception) as error:
        parse_clip(broken, "clips.clip-video-left")
    assert type(error.value).__name__ == "ProjectFormatError"

    broken = dict(document)
    broken["time_map"] = {"kind": "freeze", "speed": {"numerator": 2, "denominator": 1}}
    with pytest.raises(Exception) as error:
        parse_clip(broken, "clips.clip-video-left")
    assert type(error.value).__name__ == "ProjectFormatError"
