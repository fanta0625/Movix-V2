"""Focused tests for the final Element-level Program contribution algorithms.

Expectations are derived by hand from the coordinates, not from algorithm
output. The minimal case fixes the convention:

Asset presentation ranges -> stream-local source ranges (Core §15.5):

```text
Video  presentation_offset 1.0   asset_range [3.0, 7.0)  -> local [2.0, 6.0)
Audio1 presentation_offset 2.0   asset_range [3.0, 7.0)  -> local [1.0, 5.0)
Audio2 presentation_offset 2.5   asset_range [3.5, 6.0)  -> local [1.0, 3.5)

container origin A = min(3.0, 3.0, 3.5) = 3.0, end B = 7.0, Dc = 4.0
Clip          program [100.0, 104.0)
Video         program [100.0, 104.0)   local [0.0, 4.0)  source [2.0, 6.0)
Audio1        program [100.0, 104.0)   local [0.0, 4.0)  source [1.0, 5.0)
Audio2        program [100.5, 103.0)   local [0.5, 3.0)  source [1.0, 3.5)
```
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    CoreError,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._clip import (
    AudioElement,
    Clip,
    TrackKind,
    ElementKind,
    SubtitleElement,
    VideoElement,
)
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core import Project
from movix.core._media_target import MediaPathFlavor
from movix.program._element_evaluation import (
    collect_boundaries,
    merge_audio_contributions,
    merge_video_contributions,
    sequence_audio_contributions,
    presentation_source_range,
    select_audio_contributions,
    segment_element_program,
    select_video_layers,
    subtitle_unsupported_targets,
    video_contribution,
)
from tests.core.support import local_media_target


def _top_layer(project: Project, *, at: Time):
    layers = select_video_layers(project, at=at)
    return layers[-1] if layers else None


_EDIT_RATE = FrameRate(25)
_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)
_A2_OFFSET = Time.seconds(Fraction(5, 2))

_VIDEO = "stream-v"
_A1 = "stream-a1"
_A2 = "stream-a2"


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _range(
    start: str | int | Fraction, duration: str | int | Fraction
) -> TimeRange:
    return TimeRange(_seconds(start), _seconds(duration))


def _project() -> Project:
    project = Project.create(
        name="Element program",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        streams=(
            VideoStream(
                _VIDEO,
                Time.seconds(60),
                frame_rate=_EDIT_RATE,
                presentation_offset=_VIDEO_OFFSET,
            ),
            AudioStream(
                _A1, Time.seconds(60), 48000, presentation_offset=_A1_OFFSET
            ),
            AudioStream(
                _A2, Time.seconds(60), 48000, presentation_offset=_A2_OFFSET
            ),
        ),
        confirmed_stream_ids=(_VIDEO, _A1, _A2),
    )
    return project


_OFFSETS = {_VIDEO: _VIDEO_OFFSET, _A1: _A1_OFFSET, _A2: _A2_OFFSET}


def _component(
    element_id: str,
    stream_id: str,
    *,
    asset_start: str | int | Fraction,
    duration: str | int | Fraction,
    muted: bool = False,
) -> PlacementComponent:
    """One component whose ``asset_start`` is an Asset presentation start."""

    kind = ElementKind.VIDEO if stream_id == _VIDEO else ElementKind.AUDIO
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        kind,
        _range(asset_start, duration),
        presentation_offset=_OFFSETS[stream_id],
        stream_duration=Time.seconds(60),
        muted=muted,
    )


def _minimal_clip(*, muted_a2: bool = False) -> Clip:
    return assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _component("element-v", _VIDEO, asset_start=3, duration=4),
            _component("element-a1", _A1, asset_start=3, duration=4),
            _component(
                "element-a2",
                _A2,
                asset_start=Fraction(7, 2),
                duration=Fraction(5, 2),
                muted=muted_a2,
            ),
        ),
    )


def _place(
    project: Project,
    clip: Clip,
    *,
    track_id: str = "track-1",
    soloed: bool = False,
    muted: bool = False,
) -> Clip:
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id=track_id,
        name=track_id,
        kind=TrackKind.MEDIA,
        soloed=soloed,
        muted=muted,
    )
    editor.insert_clip(track_id, clip)
    editor.set_main_media_track(track_id)
    return clip


# --------------------------------------------------------------------------
# Minimal hand-derived case
# --------------------------------------------------------------------------


def test_minimal_case_container_and_element_mapping() -> None:
    clip = _minimal_clip()

    assert clip.timeline_range == _range(100, 4)
    video, a1, a2 = clip.elements
    assert video.clip_range == _range(0, 4)
    assert video.source_range == _range(2, 4)
    assert a1.clip_range == _range(0, 4)
    assert a1.source_range == _range(1, 4)
    # Audio2 is delayed by 0.5s and 1.5s shorter: local [0.5, 3.0), source
    # [1.0, 3.5). Nothing is stretched to the container.
    assert a2.clip_range == _range(Fraction(1, 2), Fraction(5, 2))
    assert a2.source_range == _range(1, Fraction(5, 2))
    assert clip.primary_element_id == "element-v"


def test_minimal_case_audio_contributions_per_interval() -> None:
    project = _project()
    _place(project, _minimal_clip())

    # Full container: Audio2 does not cover [100, 104), so it contributes nothing.
    full = select_audio_contributions(project, timeline_range=_range(100, 4))
    assert [(item.key.element_id, item.source_range) for item in full] == [
        ("element-a1", _range(1, 4))
    ]

    # Sub-interval [101, 102): both audio Elements contribute, each mapped from
    # its own anchor.
    sub = select_audio_contributions(project, timeline_range=_range(101, 1))
    assert [(item.key.element_id, item.source_range) for item in sub] == [
        ("element-a1", _range(2, 1)),
        ("element-a2", _range(Fraction(3, 2), 1)),
    ]
    assert [item.key.clip_id for item in sub] == ["clip-1", "clip-1"]

    # [102, 103) reaches Audio2's last instant, [103, 104) does not.
    before_end = select_audio_contributions(
        project, timeline_range=_range(102, 1)
    )
    assert [item.key.element_id for item in before_end] == [
        "element-a1",
        "element-a2",
    ]
    at_end = select_audio_contributions(project, timeline_range=_range(103, 1))
    assert [item.key.element_id for item in at_end] == ["element-a1"]
    assert at_end[0].source_range == _range(4, 1)


def test_minimal_case_presentation_offset_applied_exactly_once() -> None:
    project = _project()
    _place(project, _minimal_clip())

    video = _top_layer(project, at=_seconds(100))
    video_span = video_contribution(video, timeline_range=_range(100, 4))
    assert video_span.source_range == _range(2, 4)
    assert presentation_source_range(project, video_span) == _range(3, 4)

    # At program 101 both audio Elements resolve to asset presentation 4.0:
    # a1 = 2.0 + 2.0 (offset) and a2 = 3.5 + 0.5 (offset). The offset is added
    # once, in presentation_source_range only.
    sub = select_audio_contributions(project, timeline_range=_range(101, 1))
    assert sub[0].source_range == _range(2, 1)
    assert sub[1].source_range == _range(Fraction(3, 2), 1)
    assert presentation_source_range(project, sub[0]) == _range(4, 1)
    assert presentation_source_range(project, sub[1]) == _range(4, 1)


def test_minimal_case_boundaries() -> None:
    project = _project()
    _place(project, _minimal_clip())

    assert collect_boundaries(project, scope=_range(99, 10)) == (
        _seconds(99),
        _seconds(100),
        _seconds(Fraction(201, 2)),
        _seconds(103),
        _seconds(104),
        _seconds(109),
    )


# --------------------------------------------------------------------------
# Video validity, layer order
# --------------------------------------------------------------------------


def test_video_contributes_only_inside_its_own_validity() -> None:
    project = _project()
    # Audio1 covers the whole 4s container; the video only its first second.
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _component("element-a1", _A1, asset_start=3, duration=4),
            _component("element-v", _VIDEO, asset_start=3, duration=1),
        ),
    )
    _place(project, clip)

    assert clip.timeline_range == _range(100, 4)
    assert clip.video_elements[0].clip_range == _range(0, 1)
    assert clip.video_elements[0].source_range == _range(2, 1)

    assert _top_layer(project, at=_seconds(100)).key.element_id == (
        "element-v"
    )
    # Inside the container but outside the video Element: no picture at all.
    assert _top_layer(project, at=_seconds(101)) is None
    assert _top_layer(project, at=_seconds(103)) is None
    # Audio is unaffected by the video gap.
    assert [
        item.key.element_id
        for item in select_audio_contributions(
            project, timeline_range=_range(101, 1)
        )
    ] == ["element-a1"]


def test_video_layer_order_and_inner_gap_reveals_lower_track() -> None:
    project = _project()
    _place(
        project,
        assemble_clip(
            clip_id="clip-1",
            name="lower",
            at=_seconds(100),
            components=(
                _component("lower-v", _VIDEO, asset_start=3, duration=4),
            ),
        ),
        track_id="track-1",
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-2", name="V2", kind=TrackKind.MEDIA
    )
    editor.insert_clip(
        "track-2",
        assemble_clip(
            clip_id="clip-2",
            name="upper",
            at=_seconds(100),
            components=(
                _component("upper-v", _VIDEO, asset_start=3, duration=1),
            ),
        ),
    )

    # The later Track wins while its video Element is valid...
    assert _top_layer(project, at=_seconds(100)).key.element_id == (
        "upper-v"
    )
    # ...and the lower Track is visible again once it is not.
    assert _top_layer(project, at=_seconds(101)).key.element_id == (
        "lower-v"
    )
    assert _top_layer(project, at=_seconds(103)).key.element_id == (
        "lower-v"
    )


# --------------------------------------------------------------------------
# mute / solo
# --------------------------------------------------------------------------


def test_element_mute_removes_only_that_element() -> None:
    project = _project()
    _place(project, _minimal_clip(muted_a2=True))

    sub = select_audio_contributions(project, timeline_range=_range(101, 1))
    assert [item.key.element_id for item in sub] == ["element-a1"]


def test_track_mute_and_solo_filter_whole_tracks() -> None:
    project = _project()
    _place(
        project,
        assemble_clip(
            clip_id="clip-1",
            name="one",
            at=_seconds(100),
            components=(
                _component("a1", _A1, asset_start=3, duration=4),
            ),
        ),
        track_id="track-1",
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-2",
        name="M2",
        kind=TrackKind.MEDIA,
        soloed=True,
    )
    editor.insert_clip(
        "track-2",
        assemble_clip(
            clip_id="clip-2",
            name="two",
            at=_seconds(100),
            components=(
                _component("a2", _A2, asset_start=3, duration=4),
            ),
        ),
    )
    whole = _range(100, 4)

    assert [
        item.key.element_id
        for item in select_audio_contributions(project, timeline_range=whole)
    ] == ["a2"]

    # A Track that is both muted and soloed stays silent: mute wins.
    editor.add_track(
        track_id="track-3",
        name="M3",
        kind=TrackKind.MEDIA,
        muted=True,
        soloed=True,
    )
    editor.insert_clip(
        "track-3",
        assemble_clip(
            clip_id="clip-3",
            name="three",
            at=_seconds(100),
            components=(
                _component("a3", _A1, asset_start=20, duration=4),
            ),
        ),
    )
    assert [
        item.key.element_id
        for item in select_audio_contributions(project, timeline_range=whole)
    ] == ["a2"]


# --------------------------------------------------------------------------
# merging keeps Element identity
# --------------------------------------------------------------------------


def test_merge_only_joins_the_same_element() -> None:
    project = _project()
    _place(project, _minimal_clip())

    a1_first = select_audio_contributions(
        project, timeline_range=_range(100, 1)
    )[0]
    a1_second = select_audio_contributions(
        project, timeline_range=_range(101, 1)
    )[0]
    a2_second = select_audio_contributions(
        project, timeline_range=_range(101, 1)
    )[1]

    merged = merge_audio_contributions(a1_first, a1_second)
    assert merged is not None
    assert merged.key.element_id == "element-a1"
    assert merged.timeline_range == _range(100, 2)
    assert merged.source_range == _range(1, 2)

    # Different Element: never merged even when the ranges are adjacent.
    assert merge_audio_contributions(a1_second, a2_second) is None
    # Parallel contributors: each Element's spans merge, and the list follows
    # the Program owner's canonical order (Element order inside the Clip).
    sequenced = sequence_audio_contributions(
        project, (a2_second, a1_second, a1_first)
    )
    assert [
        (item.key.element_id, item.timeline_range, item.source_range)
        for item in sequenced
    ] == [
        ("element-a1", _range(100, 2), _range(1, 2)),
        ("element-a2", _range(101, 1), _range(Fraction(3, 2), 1)),
    ]


def test_merge_video_requires_same_element_and_contiguity() -> None:
    project = _project()
    _place(project, _minimal_clip())

    first = video_contribution(
        _top_layer(project, at=_seconds(100)),
        timeline_range=_range(100, 1),
    )
    second = video_contribution(
        _top_layer(project, at=_seconds(101)),
        timeline_range=_range(101, 1),
    )
    merged = merge_video_contributions(first, second)
    assert merged is not None
    assert merged.timeline_range == _range(100, 2)
    assert merged.source_range == _range(2, 2)


# --------------------------------------------------------------------------
# Detach equivalence and subtitle boundary
# --------------------------------------------------------------------------


def _audio_fingerprint(project: Project, timeline_range: TimeRange):
    return sorted(
        (
            item.key.element_id,
            item.key.asset_id,
            item.key.stream_id,
            item.timeline_range.start.to_fraction(),
            item.timeline_range.duration.to_fraction(),
            item.source_range.start.to_fraction(),
            item.source_range.duration.to_fraction(),
        )
        for item in select_audio_contributions(
            project, timeline_range=timeline_range
        )
    )


def test_detach_keeps_element_identity_and_media_mapping() -> None:
    project = _project()
    _place(project, _minimal_clip())
    before_full = _audio_fingerprint(project, _range(100, 4))
    before_sub = _audio_fingerprint(project, _range(101, 1))
    video_before = _top_layer(project, at=_seconds(100))

    editor = project.edit_timeline("timeline-1")
    editor.detach_clip(
        "clip-1",
        ["element-a2"],
        new_clip_ids=["clip-2"],
        new_track_ids=["track-2"],
    )

    # Element identity and media mapping are identical; only Clip/Track
    # ownership may differ.
    assert _audio_fingerprint(project, _range(100, 4)) == before_full
    assert _audio_fingerprint(project, _range(101, 1)) == before_sub
    detached = select_audio_contributions(
        project, timeline_range=_range(101, 1)
    )[1]
    assert detached.key.element_id == "element-a2"
    assert detached.key.clip_id == "clip-2"
    assert detached.key.track_id == "track-2"

    video_after = _top_layer(project, at=_seconds(100))
    assert video_after.key.element_id == video_before.key.element_id
    assert (
        video_contribution(
            video_after, timeline_range=_range(100, 4)
        ).source_range
        == _range(2, 4)
    )


def test_subtitle_elements_keep_the_unsupported_boundary() -> None:
    project = _project()
    base = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _component("element-a1", _A1, asset_start=3, duration=4),
        ),
    )
    with_subtitle = Clip(
        id="clip-1",
        name="Shot",
        timeline_range=base.timeline_range,
        elements=(
            base.audio_elements[0],
            SubtitleElement(
                "element-s", "Cue", _range(0, 2)
            ),
        ),
        primary_element_id="element-a1",
    )
    _place(project, with_subtitle)

    assert subtitle_unsupported_targets(project) == (
        ("track-1", "clip-1", "element-s"),
    )
    # Media contributions still resolve; the unsupported boundary is what
    # Preview/Export must block on, never a silent drop.
    assert [
        item.key.element_id
        for item in select_audio_contributions(
            project, timeline_range=_range(100, 4)
        )
    ] == ["element-a1"]


def test_contributions_require_a_project() -> None:
    with pytest.raises(CoreError) as error:
        select_audio_contributions(
            object(), timeline_range=_range(0, 1)
        )

    assert error.value.code is ErrorCode.INVALID_PROJECT

# --------------------------------------------------------------------------
# Segmented evaluation (the shape the final evaluator must use)
# --------------------------------------------------------------------------


def test_segmented_evaluation_keeps_delayed_short_audio_over_the_whole_clip() -> None:
    project = _project()
    _place(project, _minimal_clip())
    container = _range(100, 4)

    # Querying the whole container would drop Audio2 entirely, because it must
    # cover the queried interval and its own range is [100.5, 103).
    naive = select_audio_contributions(project, timeline_range=container)
    assert [item.key.element_id for item in naive] == ["element-a1"]

    program = segment_element_program(project, scope=container)

    # Segmented: Audio1 covers the whole container, Audio2 exactly its own range,
    # and each is contiguous-contiguous so merging rebuilds one span per Element.
    assert [
        (item.key.element_id, item.timeline_range, item.source_range)
        for item in program.audio
    ] == [
        ("element-a1", _range(100, 4), _range(1, 4)),
        (
            "element-a2",
            _range(Fraction(201, 2), Fraction(5, 2)),
            _range(1, Fraction(5, 2)),
        ),
    ]
    assert [
        (item.key.element_id, item.timeline_range, item.source_range)
        for item in program.video
    ] == [("element-v", _range(100, 4), _range(2, 4))]


def test_segmented_evaluation_stops_video_at_element_and_layer_changes() -> None:
    project = _project()
    _place(
        project,
        assemble_clip(
            clip_id="clip-1",
            name="lower",
            at=_seconds(100),
            components=(
                _component("lower-v", _VIDEO, asset_start=3, duration=4),
            ),
        ),
        track_id="track-1",
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-2", name="V2", kind=TrackKind.MEDIA
    )
    editor.insert_clip(
        "track-2",
        assemble_clip(
            clip_id="clip-2",
            name="upper",
            at=_seconds(100),
            components=(
                _component("upper-v", _VIDEO, asset_start=3, duration=1),
            ),
        ),
    )

    program = segment_element_program(project, scope=_range(100, 4))

    # Both layers remain Program layers: the lower layer continues under the
    # upper layer, so the same Element's spans merge and the upper layer is a
    # separate ordered layer over the overlap.
    assert [
        (item.key.element_id, item.timeline_range, item.source_range)
        for item in program.video
    ] == [
        ("lower-v", _range(100, 1), _range(2, 1)),
        ("upper-v", _range(100, 1), _range(2, 1)),
        ("lower-v", _range(101, 3), _range(3, 3)),
    ]


def test_segmented_evaluation_preserves_element_identity_across_detach() -> None:
    project = _project()
    _place(project, _minimal_clip())
    container = _range(100, 4)
    before = segment_element_program(project, scope=container)

    editor = project.edit_timeline("timeline-1")
    editor.detach_clip(
        "clip-1",
        ["element-a2"],
        new_clip_ids=["clip-2"],
        new_track_ids=["track-2"],
    )

    after = segment_element_program(project, scope=container)

    def _fingerprint(program):
        return [
            (
                item.key.element_id,
                item.key.asset_id,
                item.key.stream_id,
                item.timeline_range.start.to_fraction(),
                item.timeline_range.duration.to_fraction(),
                item.source_range.start.to_fraction(),
                item.source_range.duration.to_fraction(),
            )
            for item in program.audio
        ]

    assert _fingerprint(after) == _fingerprint(before)
    assert [
        (item.key.element_id, item.timeline_range, item.source_range)
        for item in after.video
    ] == [
        (item.key.element_id, item.timeline_range, item.source_range)
        for item in before.video
    ]
    # Ownership changed, identity did not.
    assert after.audio[1].key.clip_id == "clip-2"
    assert before.audio[1].key.clip_id == "clip-1"

def test_video_a_b_a_occlusion_keeps_three_time_ordered_spans() -> None:
    """Lower Track (A) covers the whole scope; upper Track (B) only its middle."""

    project = _project()
    _place(
        project,
        assemble_clip(
            clip_id="clip-a",
            name="A",
            at=_seconds(100),
            components=(
                _component("A-v", _VIDEO, asset_start=3, duration=4),
            ),
        ),
        track_id="track-1",
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-2", name="B", kind=TrackKind.MEDIA
    )
    editor.insert_clip(
        "track-2",
        assemble_clip(
            clip_id="clip-b",
            name="B",
            at=_seconds(101),
            components=(
                _component("B-v", _VIDEO, asset_start=4, duration=1),
            ),
        ),
    )

    program = segment_element_program(project, scope=_range(100, 4))

    # A is a continuous lower layer; B is an upper layer only over its own
    # span. A's spans merge because A never leaves the Program layer stack.
    assert [
        (item.key.element_id, item.timeline_range, item.source_range)
        for item in program.video
    ] == [
        ("A-v", _range(100, 2), _range(2, 2)),
        ("B-v", _range(101, 1), _range(3, 1)),
        ("A-v", _range(102, 2), _range(4, 2)),
    ]


def test_audio_parallel_elements_merge_in_canonical_contributor_order() -> None:
    project = _project()
    _place(project, _minimal_clip())

    program = segment_element_program(project, scope=_range(100, 4))

    # Audio is parallel: each Element is merged per contributor and the list is
    # emitted in the Program owner's order (Track, then Clip, then Element).
    assert [
        (item.key.element_id, item.timeline_range, item.source_range)
        for item in program.audio
    ] == [
        ("element-a1", _range(100, 4), _range(1, 4)),
        (
            "element-a2",
            _range(Fraction(201, 2), Fraction(5, 2)),
            _range(1, Fraction(5, 2)),
        ),
    ]
