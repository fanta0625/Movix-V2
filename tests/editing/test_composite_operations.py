"""Focused tests for the composite placement/detach editing candidates.

These are **candidate-level** regressions for the four placement semantics
(append / place / insert / overwrite) and detach. They are not the formal
operation/session/history wiring: no ProjectSession, history, dirty or revision
is exercised here.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    ContainerStreamBinding,
    StreamKind,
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
from movix.core._clip import TrackKind, ElementKind
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core import Project
from movix.editing._operations import (
    SplitIdentity,
    append_clip,
    detach_clip,
    insert_clip,
    overwrite_clip,
    place_clip,
)
from tests.core.support import (
    local_media_target,
    video_baseline_for,
)

_EDIT_RATE = FrameRate(25)
_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)
_A2_OFFSET = Time.seconds(Fraction(5, 2))


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project(*, locked: bool = False, second_track: bool = False) -> Project:
    project = Project.create(
        name="Ops",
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
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_VIDEO_OFFSET,
            frame_rate=_EDIT_RATE,
            container_stream_index=0,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_VIDEO_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                48000,
                presentation_offset=_A1_OFFSET,
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                48000,
                presentation_offset=_A2_OFFSET,
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1",
        name="M1",
        kind=TrackKind.MEDIA,
        locked=locked,
    )
    editor.set_main_media_track("track-1")
    if second_track:
        editor.add_track(
            track_id="track-2", name="M2", kind=TrackKind.MEDIA
        )
    return project


def _video_component(
    element_id: str,
    *,
    duration: str | int | Fraction,
    asset_start: str | int | Fraction = 1,
) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "stream-v",
        ElementKind.VIDEO,
        TimeRange(_seconds(asset_start), _seconds(duration)),
        presentation_offset=_VIDEO_OFFSET,
        stream_duration=Time.seconds(20),
    )


def _place_video(
    project: Project,
    *,
    at: str | int | Fraction,
    duration: str | int | Fraction,
    clip_id: str,
    element_id: str,
    track_id: str = "track-1",
):
    return place_clip(
        project=project,
        components=(_video_component(element_id, duration=duration),),
        clip_id=clip_id,
        name="Shot",
        at=_seconds(at),
        track_id=track_id,
    )


# ---------------------------------------------------------------------------
# Append / Place
# ---------------------------------------------------------------------------


def test_append_lands_at_the_timeline_content_end() -> None:
    empty = _project()
    first = append_clip(
        project=empty,
        components=(_video_component("element-a", duration=4),),
        clip_id="clip-a",
        name="A",
        track_id="track-1",
    )
    assert first.clip.timeline_range == TimeRange(_seconds(0), _seconds(4))
    assert empty.timeline.clips == ()

    placed = _place_video(
        first.project, at=10, duration=4, clip_id="clip-b", element_id="element-b"
    ).project
    appended = append_clip(
        project=placed,
        components=(_video_component("element-c", duration=2),),
        clip_id="clip-c",
        name="C",
        track_id="track-1",
    )
    assert appended.clip.timeline_range == TimeRange(_seconds(14), _seconds(2))


def test_place_overlap_is_rejected_with_zero_side_effect() -> None:
    project = _place_video(
        _project(), at=0, duration=4, clip_id="clip-a", element_id="element-a"
    ).project

    with pytest.raises(CoreError):
        _place_video(
            project, at=2, duration=4, clip_id="clip-b", element_id="element-b"
        )

    assert [clip.id for clip in project.timeline.clips] == ["clip-a"]


# ---------------------------------------------------------------------------
# Insert: participating-Track displacement
# ---------------------------------------------------------------------------


def test_insert_displaces_content_on_participating_tracks() -> None:
    project = _project(second_track=True)
    project = _place_video(
        project, at=12, duration=4, clip_id="clip-1", element_id="element-1"
    ).project
    project = _place_video(
        project,
        at=12,
        duration=4,
        clip_id="clip-2",
        element_id="element-2",
        track_id="track-2",
    ).project

    result = insert_clip(
        project=project,
        components=(_video_component("element-new", duration=3),),
        clip_id="clip-new",
        name="New",
        at=_seconds(11),
        track_id="track-1",
    )

    assert result.clip.timeline_range == TimeRange(_seconds(11), _seconds(3))
    assert result.project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _seconds(15), _seconds(4)
    )
    assert result.project.timeline.get_clip("clip-2").timeline_range == TimeRange(
        _seconds(15), _seconds(4)
    )


def test_insert_does_not_move_content_before_the_record_time() -> None:
    project = _place_video(
        _project(), at=0, duration=4, clip_id="clip-1", element_id="element-1"
    ).project

    result = insert_clip(
        project=project,
        components=(_video_component("element-new", duration=2),),
        clip_id="clip-new",
        name="New",
        at=_seconds(6),
        track_id="track-1",
    )

    assert result.project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _seconds(0), _seconds(4)
    )
    assert result.clip.timeline_range == TimeRange(_seconds(6), _seconds(2))


def test_insert_rejects_a_sync_locked_clip_crossing_the_record_time() -> None:
    """``TE-REQ-102``: a crossing participant cannot be displaced."""

    project = _place_video(
        _project(second_track=True),
        at=0,
        duration=4,
        clip_id="clip-1",
        element_id="element-1",
    ).project
    project = _place_video(
        project,
        at=10,
        duration=4,
        clip_id="crossing",
        element_id="element-crossing",
        track_id="track-2",
    ).project

    with pytest.raises(CoreError) as raised:
        insert_clip(
            project=project,
            components=(_video_component("element-new", duration=2),),
            clip_id="clip-new",
            name="New",
            at=_seconds(12),
            track_id="track-1",
        )

    assert raised.value.code is ErrorCode.INVALID_OPERATION
    assert project.timeline.get_clip("crossing").timeline_range == TimeRange(
        _seconds(10), _seconds(4)
    )
    assert project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _seconds(0), _seconds(4)
    )
    with pytest.raises(CoreError):
        project.timeline.get_clip("clip-new")


def test_insert_allows_a_participant_clip_ending_at_the_record_time() -> None:
    project = _place_video(
        _project(second_track=True),
        at=0,
        duration=4,
        clip_id="clip-1",
        element_id="element-1",
    ).project
    project = _place_video(
        project,
        at=8,
        duration=4,
        clip_id="abutting",
        element_id="element-abutting",
        track_id="track-2",
    ).project

    result = insert_clip(
        project=project,
        components=(_video_component("element-new", duration=2),),
        clip_id="clip-new",
        name="New",
        at=_seconds(12),
        track_id="track-1",
    )

    assert result.clip.timeline_range == TimeRange(_seconds(12), _seconds(2))
    assert result.project.timeline.get_clip("abutting").timeline_range == TimeRange(
        _seconds(8), _seconds(4)
    )


def test_insert_shifts_a_participant_clip_starting_at_the_record_time() -> None:
    project = _place_video(
        _project(second_track=True),
        at=0,
        duration=4,
        clip_id="clip-1",
        element_id="element-1",
    ).project
    project = _place_video(
        project,
        at=12,
        duration=4,
        clip_id="downstream",
        element_id="element-downstream",
        track_id="track-2",
    ).project

    result = insert_clip(
        project=project,
        components=(_video_component("element-new", duration=2),),
        clip_id="clip-new",
        name="New",
        at=_seconds(12),
        track_id="track-1",
    )

    assert result.project.timeline.get_clip("downstream").timeline_range == (
        TimeRange(_seconds(14), _seconds(4))
    )


def test_insert_leaves_a_non_participating_crossing_track_untouched() -> None:
    """A ``sync_locked=False`` Track never participates, crossing or not."""

    project = _project(second_track=True)
    project.edit_timeline("timeline-1").set_track_sync_locked("track-2", False)
    project = _place_video(
        project,
        at=10,
        duration=4,
        clip_id="crossing",
        element_id="element-crossing",
        track_id="track-2",
    ).project

    result = insert_clip(
        project=project,
        components=(_video_component("element-new", duration=2),),
        clip_id="clip-new",
        name="New",
        at=_seconds(12),
        track_id="track-1",
    )

    assert result.project.timeline.get_clip("crossing").timeline_range == TimeRange(
        _seconds(10), _seconds(4)
    )


def test_insert_locked_participant_rejects_only_when_it_would_move() -> None:
    project = _project(second_track=True)
    project = _place_video(
        project,
        at=0,
        duration=4,
        clip_id="upstream",
        element_id="element-upstream",
        track_id="track-2",
    ).project
    project = _place_video(
        project,
        at=12,
        duration=4,
        clip_id="downstream",
        element_id="element-downstream",
        track_id="track-2",
    ).project
    project.edit_timeline("timeline-1").set_track_locked("track-2", True)

    # The insert at 18 only creates new main-Track content, so the locked Track
    # is not actually modified and the insert stays legal.
    result = insert_clip(
        project=project,
        components=(_video_component("element-new", duration=2),),
        clip_id="clip-new",
        name="New",
        at=_seconds(18),
        track_id="track-1",
    )
    assert result.project.timeline.get_clip("upstream").timeline_range == TimeRange(
        _seconds(0), _seconds(4)
    )
    assert result.project.timeline.get_clip("downstream").timeline_range == (
        TimeRange(_seconds(12), _seconds(4))
    )

    # The insert at 12 would displace the locked participant's downstream Clip,
    # so the whole candidate rejects with zero side effect.
    with pytest.raises(CoreError) as raised:
        insert_clip(
            project=project,
            components=(_video_component("element-new", duration=2),),
            clip_id="clip-new-2",
            name="New",
            at=_seconds(12),
            track_id="track-1",
        )
    assert raised.value.code is ErrorCode.TRACK_LOCKED
    assert project.timeline.get_clip("downstream").timeline_range == TimeRange(
        _seconds(12), _seconds(4)
    )
    with pytest.raises(CoreError):
        project.timeline.get_clip("clip-new-2")


# ---------------------------------------------------------------------------
# Overwrite: trimming across multiple Clips
# ---------------------------------------------------------------------------


def test_overwrite_trims_multiple_intersecting_clips() -> None:
    project = _project()
    project = _place_video(
        project, at=0, duration=4, clip_id="clip-a", element_id="element-a"
    ).project
    project = _place_video(
        project, at=4, duration=4, clip_id="clip-b", element_id="element-b"
    ).project

    result = overwrite_clip(
        project=project,
        components=(_video_component("element-new", duration=4),),
        clip_id="clip-new",
        name="New",
        at=_seconds(2),
        track_id="track-1",
    )

    assert result.clip.timeline_range == TimeRange(_seconds(2), _seconds(4))
    assert result.project.timeline.get_clip("clip-a").timeline_range == TimeRange(
        _seconds(0), _seconds(2)
    )
    assert result.project.timeline.get_clip("clip-b").timeline_range == TimeRange(
        _seconds(6), _seconds(2)
    )


def test_overwrite_crossing_clip_splits_into_left_and_right_residue() -> None:
    project = _place_video(
        _project(), at=0, duration=10, clip_id="clip-a", element_id="element-a"
    ).project

    result = overwrite_clip(
        project=project,
        components=(_video_component("element-new", duration=2),),
        clip_id="clip-new",
        name="New",
        at=_seconds(4),
        track_id="track-1",
        split_identities=(
            SplitIdentity(
                "clip-right-split", ("element-right-split",)
            ),
        ),
    )

    assert result.project.timeline.get_clip("clip-a").timeline_range == TimeRange(
        _seconds(0), _seconds(4)
    )
    assert result.project.timeline.get_clip(
        "clip-right-split"
    ).timeline_range == TimeRange(_seconds(6), _seconds(4))
    assert result.clip.timeline_range == TimeRange(_seconds(4), _seconds(2))


def test_overwrite_keeps_both_residues_when_the_cut_region_has_no_elements() -> None:
    """A cut region without Elements must not mis-reject a legal two-sided result."""

    project = _project()
    clip = assemble_clip(
        clip_id="clip-a",
        name="A",
        at=_seconds(0),
        components=(
            PlacementComponent(
                "element-a1",
                "asset-1",
                "stream-a1",
                ElementKind.AUDIO,
                TimeRange(_seconds(2), _seconds(2)),
                presentation_offset=_A1_OFFSET,
                stream_duration=Time.seconds(20),
            ),
            PlacementComponent(
                "element-a2",
                "asset-1",
                "stream-a2",
                ElementKind.AUDIO,
                TimeRange(_seconds(10), _seconds(2)),
                presentation_offset=_A2_OFFSET,
                stream_duration=Time.seconds(20),
            ),
        ),
    )
    project.edit_timeline("timeline-1").insert_clip("track-1", clip)

    result = overwrite_clip(
        project=project,
        components=(_video_component("element-new", duration=4),),
        clip_id="clip-new",
        name="New",
        at=_seconds(3),
        track_id="track-1",
        # Only the right residue needs a new Clip ID; no Element crosses both
        # cuts, so no new Element IDs are consumed.
        split_identities=(SplitIdentity("clip-right", ()),),
    )

    # The input Project is unchanged.
    assert [item.id for item in project.timeline.clips] == ["clip-a"]
    # Left residue keeps the original Clip and Element IDs.
    left = result.project.timeline.get_clip("clip-a")
    assert left.timeline_range == TimeRange(_seconds(0), _seconds(3))
    assert [element.id for element in left.elements] == ["element-a1"]
    assert left.elements[0].clip_range == TimeRange(_seconds(0), _seconds(2))
    assert left.elements[0].source_range == TimeRange(_seconds(0), _seconds(2))
    # Right residue is the new Clip and keeps its own Element ID.
    right = result.project.timeline.get_clip("clip-right")
    assert right.timeline_range == TimeRange(_seconds(7), _seconds(3))
    assert [element.id for element in right.elements] == ["element-a2"]
    assert right.elements[0].clip_range == TimeRange(_seconds(1), _seconds(2))
    assert right.elements[0].source_range == TimeRange(
        _seconds(Fraction(15, 2)), _seconds(2)
    )
    # The new Clip sits exactly on the overwrite range.
    assert result.clip.timeline_range == TimeRange(_seconds(3), _seconds(4))


# ---------------------------------------------------------------------------
# Short / delayed element mapping and failure atomicity
# ---------------------------------------------------------------------------


def test_short_delayed_audio_keeps_its_own_local_and_source_mapping() -> None:
    project = _project()
    components = (
        _video_component("element-v", duration=4),
        PlacementComponent(
            "element-a2",
            "asset-1",
            "stream-a2",
            ElementKind.AUDIO,
            TimeRange(_seconds(Fraction(5, 2)), _seconds(Fraction(3, 2))),
            presentation_offset=_A2_OFFSET,
            stream_duration=Time.seconds(20),
        ),
    )

    result = place_clip(
        project=project,
        components=components,
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        track_id="track-1",
    )

    video, audio = result.clip.elements
    assert video.clip_range == TimeRange(_seconds(0), _seconds(4))
    assert video.source_range == TimeRange(_seconds(0), _seconds(4))
    assert audio.clip_range == TimeRange(
        _seconds(Fraction(3, 2)), _seconds(Fraction(3, 2))
    )
    assert audio.source_range == TimeRange(
        _seconds(0), _seconds(Fraction(3, 2))
    )


def test_out_of_bounds_source_rejects_with_input_project_unchanged() -> None:
    project = _project()
    bad = PlacementComponent(
        "element-bad",
        "asset-1",
        "stream-v",
        ElementKind.VIDEO,
        TimeRange(_seconds(1), _seconds(24)),
        presentation_offset=_VIDEO_OFFSET,
        stream_duration=Time.seconds(20),
    )

    with pytest.raises(CoreError) as error:
        place_clip(
            project=project,
            components=(bad,),
            clip_id="clip-bad",
            name="Bad",
            at=_seconds(0),
            track_id="track-1",
        )

    assert error.value.code is ErrorCode.SOURCE_OUT_OF_BOUNDS
    assert project.timeline.clips == ()


def test_locked_target_rejects_with_input_project_unchanged() -> None:
    project = _project(locked=True)

    with pytest.raises(CoreError) as error:
        _place_video(
            project, at=0, duration=4, clip_id="clip-a", element_id="element-a"
        )

    assert error.value.code is ErrorCode.TRACK_LOCKED
    assert project.timeline.clips == ()


# ---------------------------------------------------------------------------
# Detach
# ---------------------------------------------------------------------------


def test_detach_clip_applies_the_plan_without_mutating_the_input() -> None:
    project = _project()
    placed = place_clip(
        project=project,
        components=(
            _video_component("element-v", duration=4),
            PlacementComponent(
                "element-a1",
                "asset-1",
                "stream-a1",
                ElementKind.AUDIO,
                TimeRange(_seconds(3), _seconds(4)),
                presentation_offset=_A1_OFFSET,
                stream_duration=Time.seconds(20),
            ),
            PlacementComponent(
                "element-a2",
                "asset-1",
                "stream-a2",
                ElementKind.AUDIO,
                TimeRange(_seconds(Fraction(7, 2)), _seconds(Fraction(5, 2))),
                presentation_offset=_A2_OFFSET,
                stream_duration=Time.seconds(20),
            ),
        ),
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        track_id="track-1",
    )

    result = detach_clip(
        project=placed.project,
        clip_id="clip-1",
        element_ids=("element-a2",),
        new_clip_ids=("clip-detached",),
        new_track_ids=("track-detached",),
    )

    assert [clip.id for clip in placed.project.timeline.clips] == ["clip-1"]
    assert {clip.id for clip in result.project.timeline.clips} == {
        "clip-1",
        "clip-detached",
    }
    assert any(
        track.id == "track-detached" for track in result.project.timeline.tracks
    )
    # Core's exact Clip -> Track mapping is preserved, not re-derived by order.
    placements = {item.clip_id: item for item in result.mapping.detached}
    assert placements["clip-detached"].track_id == "track-detached"
    assert placements["clip-detached"].moved_to_new_track is True
    assert result.mapping.remaining is not None
    assert result.mapping.remaining.track_id == "track-1"
    assert result.mapping.original_id_owner_clip_id == "clip-1"
