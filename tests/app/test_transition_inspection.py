"""Exact cut geometry estimates never constitute physical media evidence."""

from fractions import Fraction
from dataclasses import replace

import pytest

from movix.app._transition_inspection import (
    _CutAlignment, _inspect_cross_dissolve,
)
from movix.core import (
    Clip, ClipCompositing, FrameRate, LocalSemanticMediaTarget,
    MediaPathFlavor, ProgramCanvas, ProgramSettings, Project, Time,
    TimeRange, TrackKind,
    VideoElement, VideoStream, create_project_semantic_snapshot,
)


def _cut_project(
    *, rate: FrameRate = FrameRate(25),
    left_handle: int = 40, right_handle: int = 20,
    left_visible: int = 50, right_visible: int = 60,
    unknown_duration: bool = False, confirmed: bool = True,
    gap: int = 0, presentation_offset: Time = Time.zero(),
) -> Project:
    project = Project.create(
        name="Transition inspection", timeline_name="Timeline",
        sequence_name="Sequence", program_settings=ProgramSettings(
                edit_rate=rate, canvas=ProgramCanvas(1920, 1080, Fraction(1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    for index, start, visible, source_start, handle in (
        (0, 0, left_visible, 10, left_handle),
        (1, left_visible + gap, right_visible, right_handle, 5),
    ):
        asset_id = f"asset-{index}"
        stream = VideoStream(
            id="video", frame_rate=rate,
            duration=(None if unknown_duration else Time.frames(
                source_start + visible + handle, rate,
            )),
            presentation_offset=presentation_offset,
        )
        project.add_asset(
            asset_id=asset_id, name=asset_id,
            semantic_media_target=LocalSemanticMediaTarget(
                MediaPathFlavor.POSIX, f"/transition/{asset_id}.mov",
            ),
            streams=(stream, VideoStream(id="other-video", frame_rate=rate)),
            confirmed_stream_ids=("video",) if confirmed else ("other-video",),
        )
        element = VideoElement(
            f"video-{index}", asset_id, "video",
            TimeRange(
                Time.frames(source_start, rate), Time.frames(visible, rate),
            ),
            TimeRange(Time.zero(), Time.frames(visible, rate)),
        )
        editor.insert_clip("track", Clip(
            id=f"clip-{index}", name=f"<Clip {index}>",
            timeline_range=TimeRange(
                Time.frames(start, rate), Time.frames(visible, rate),
            ),
            elements=(element,), primary_element_id=element.id,
            compositing=ClipCompositing(),
        ))
    return project


@pytest.mark.parametrize("alignment,required,maximum,start", [
    (_CutAlignment.CENTER, (3, 2), 41, 48),
    (_CutAlignment.BEFORE, (0, 5), 20, 45),
    (_CutAlignment.AFTER, (5, 0), 40, 50),
])
def test_alignment_maps_opposite_handle_and_odd_frame(
    alignment: _CutAlignment, required: tuple[int, int], maximum: int,
    start: int,
) -> None:
    project = _cut_project()
    baseline = create_project_semantic_snapshot(project)
    result = _inspect_cross_dissolve(project, ("clip-0",), 5, alignment)
    assert result.fits_declared_bounds
    assert (
        result.left_required_frames, result.right_required_frames,
    ) == required
    assert (result.left_handle_frames, result.right_handle_frames) == (40, 20)
    assert result.maximum_frames == maximum
    assert result.requested_range == TimeRange(
        Time.frames(start, FrameRate(25)), Time.frames(5, FrameRate(25)),
    )
    assert create_project_semantic_snapshot(project) == baseline
    at_limit = _inspect_cross_dissolve(project, ("clip-0",), maximum, alignment)
    assert at_limit.fits_declared_bounds
    over = _inspect_cross_dissolve(project, ("clip-0",), maximum + 1, alignment)
    assert over.reason == "insufficient_handles"


@pytest.mark.parametrize("alignment,maximum", [
    (_CutAlignment.CENTER, 5), (_CutAlignment.BEFORE, 2),
    (_CutAlignment.AFTER, 3),
])
def test_visible_clip_ranges_also_limit_duration(
    alignment: _CutAlignment, maximum: int,
) -> None:
    project = _cut_project(left_visible=2, right_visible=3)
    assert _inspect_cross_dissolve(
        project, ("clip-1", "clip-0"), 5, alignment,
    ).maximum_frames == maximum


@pytest.mark.parametrize("alignment,maximum", [
    (_CutAlignment.CENTER, 0), (_CutAlignment.BEFORE, 20),
    (_CutAlignment.AFTER, 0),
])
def test_zero_handle_is_explicit(
    alignment: _CutAlignment, maximum: int,
) -> None:
    result = _inspect_cross_dissolve(
        _cut_project(left_handle=0), ("clip-0",), 5, alignment,
    )
    assert result.left_handle_frames == 0
    assert result.maximum_frames == maximum
    assert result.left_required_frames == (
        0 if alignment is _CutAlignment.BEFORE else
        5 if alignment is _CutAlignment.AFTER else 3
    )


def test_ntsc_offset_preserves_stream_local_handles() -> None:
    rate = FrameRate(30_000, 1_001)
    result = _inspect_cross_dissolve(
        _cut_project(rate=rate, presentation_offset=Time.seconds(9)),
        ("clip-0",), 41, _CutAlignment.CENTER,
    )
    assert result.fits_declared_bounds
    assert result.maximum_frames == 41
    assert result.requested_range == TimeRange(
        Time.frames(30, rate), Time.frames(41, rate),
    )


@pytest.mark.parametrize("selected", [
    (), ("clip-1",), ("missing",), ("clip-0", "clip-0"),
    ("clip-0", "clip-1", "missing"),
])
def test_selection_is_exact_not_guessed(selected: tuple[str, ...]) -> None:
    result = _inspect_cross_dissolve(
        _cut_project(), selected, 5, _CutAlignment.CENTER,
    )
    assert result.reason == "select_adjacent_clips"
    assert result.maximum_frames is None


def test_gap_does_not_create_cut() -> None:
    result = _inspect_cross_dissolve(
        _cut_project(gap=1), ("clip-0", "clip-1"), 5, _CutAlignment.CENTER,
    )
    assert result.reason == "select_adjacent_clips"


def test_touching_clips_on_different_tracks_are_not_a_cut() -> None:
    project = _cut_project()
    editor = project.edit_timeline(project.timeline.id)
    right = project.timeline.get_clip("clip-1")
    editor.add_track(track_id="other-track", name="V2", kind=TrackKind.MEDIA)
    editor.remove_clip(right.id)
    editor.insert_clip("other-track", right)
    result = _inspect_cross_dissolve(
        project, ("clip-0", "clip-1"), 5, _CutAlignment.CENTER,
    )
    assert result.reason == "select_adjacent_clips"


def test_video_ending_inside_container_does_not_supply_cut_picture() -> None:
    project = _cut_project()
    left = project.timeline.get_clip("clip-0")
    video = left.video_elements[0]
    duration = video.clip_range.duration - FrameRate(25).frame_duration
    shortened = replace(
        video, source_range=TimeRange(video.source_range.start, duration),
        clip_range=TimeRange(Time.zero(), duration),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.remove_clip(left.id)
    editor.insert_clip("track", Clip(
        left.id, left.name, left.timeline_range, (shortened,),
        primary_element_id=shortened.id, compositing=left.compositing,
    ))
    result = _inspect_cross_dissolve(
        project, ("clip-0",), 5, _CutAlignment.CENTER,
    )
    assert result.reason == "video_boundary_required"


@pytest.mark.parametrize("options,reason", [
    ({"unknown_duration": True}, "source_duration_unknown"),
    ({"confirmed": False}, "stream_confirmation_required"),
])
def test_unknown_evidence_never_turns_into_zero_or_success(
    options: dict[str, bool], reason: str,
) -> None:
    result = _inspect_cross_dissolve(
        _cut_project(**options), ("clip-0",), 5, _CutAlignment.BEFORE,
    )
    assert result.reason == reason
    assert result.maximum_frames is None


@pytest.mark.parametrize("duration", [0, -1, True, 1.5, Fraction(5)])
def test_positive_whole_frame_duration_required(duration: object) -> None:
    with pytest.raises(ValueError):
        _inspect_cross_dissolve(
            _cut_project(), ("clip-0",), duration, _CutAlignment.CENTER,
        )
