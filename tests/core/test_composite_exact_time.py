"""Exact 30000/1001 edit-rate and 48 kHz Audio Element logical time.

The pre-cutover linked-A/V suite proved that an NTSC edit rate plus a 48 kHz
Audio Element keeps exact ``Fraction`` time through placement, edits and the
codec boundary, with no float and no persisted sample index. The composite
model owns the same invariant through ``Time``/``FrameRate`` and each Element's
``clip_range``/``source_range``; this keeps a focused final-model oracle for
that intent after the old files were deleted.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioStream,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._clip import ElementKind, TrackKind
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.core._sampling import resolve_element_video_sample
from tests.core.support import local_media_target, round_trip_project

_EDIT_RATE = FrameRate(30000, 1001)
_ONE_FRAME = Fraction(1001, 30000)


def _frames(count: int) -> Time:
    return Time.seconds(_ONE_FRAME * count)


def _project() -> Project:
    project = Project.create(
        name="Exact time",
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
            VideoStream("stream-v", Time.seconds(20), frame_rate=_EDIT_RATE),
            AudioStream("stream-a1", Time.seconds(20), 48000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1"),
    )
    return project


def _component(
    element_id: str,
    stream_id: str,
    kind: ElementKind,
) -> PlacementComponent:
    # Source In/Out is frame-aligned at the NTSC rate for the Video Element;
    # the Audio Element keeps a continuous logical range.
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        kind,
        TimeRange(_frames(15), _frames(30)),
        stream_duration=Time.seconds(20),
    )


def _composite_project() -> Project:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_frames(30),
        components=(
            _component("element-v", "stream-v", ElementKind.VIDEO),
            _component("element-a1", "stream-a1", ElementKind.AUDIO),
        ),
    )
    editor.insert_clip("track-1", clip)
    return project


def test_placement_keeps_exact_ntsc_and_audio_logical_time() -> None:
    project = _composite_project()
    clip = project.timeline.get_clip("clip-1")

    assert clip.timeline_range == TimeRange(_frames(30), _frames(30))
    video = next(
        element for element in clip.elements if element.id == "element-v"
    )
    audio = next(
        element for element in clip.elements if element.id == "element-a1"
    )
    assert video.source_range == TimeRange(_frames(15), _frames(30))
    assert audio.source_range == TimeRange(_frames(15), _frames(30))

    sample = resolve_element_video_sample(project, "element-v", _frames(31))
    assert sample is not None
    # One frame into the container is exactly one source frame later.
    assert sample.source_time == _frames(16)


def test_move_and_trim_keep_exact_logical_time() -> None:
    project = _composite_project()
    editor = project.edit_timeline("timeline-1")

    editor.move_clip("clip-1", target_track_id="track-1", at=_frames(120))
    assert project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _frames(120), _frames(30)
    )

    trimmed = editor.trim_clip_start("clip-1", _frames(135))
    assert trimmed.timeline_range == TimeRange(_frames(135), _frames(15))
    for element in trimmed.elements:
        assert element.clip_range == TimeRange(
            Time.zero(), _frames(15)
        )
        assert element.source_range == TimeRange(_frames(30), _frames(15))


def test_ntsc_composite_round_trip_is_value_for_value() -> None:
    project = _composite_project()
    snapshot = create_project_semantic_snapshot(project)

    restored = round_trip_project(project)

    assert create_project_semantic_snapshot(restored) == snapshot
    clip = restored.timeline.get_clip("clip-1")
    assert clip.timeline_range.start.to_fraction() == _ONE_FRAME * 30
    for element in clip.elements:
        assert element.source_range.start.to_fraction() == _ONE_FRAME * 15
