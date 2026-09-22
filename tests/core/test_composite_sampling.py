"""Focused tests for Element-level composite sampling resolution."""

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
from movix.core._clip import TrackKind, ElementKind
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core import Project
from movix.core._sampling import (
    resolve_element_audio_sample,
    resolve_element_video_sample,
)
from tests.core.support import local_media_target

_EDIT_RATE = FrameRate(25)
_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project(*, second_track: bool = False) -> Project:
    project = Project.create(
        name="Sampling",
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
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_VIDEO_OFFSET,
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                48000,
                presentation_offset=_A1_OFFSET,
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="track-1", name="M1", kind=TrackKind.MEDIA
    )
    editor.set_main_media_track("track-1")
    if second_track:
        editor.add_track(
            track_id="track-2", name="M2", kind=TrackKind.MEDIA
        )
    return project


def _components(prefix: str = "element") -> tuple[PlacementComponent, ...]:
    return (
        PlacementComponent(
            f"{prefix}-v",
            "asset-1",
            "stream-v",
            ElementKind.VIDEO,
            TimeRange(_seconds(3), _seconds(4)),
            presentation_offset=_VIDEO_OFFSET,
            stream_duration=Time.seconds(20),
        ),
        PlacementComponent(
            f"{prefix}-a1",
            "asset-1",
            "stream-a1",
            ElementKind.AUDIO,
            TimeRange(_seconds(3), _seconds(4)),
            presentation_offset=_A1_OFFSET,
            stream_duration=Time.seconds(20),
        ),
    )


def _place(
    project: Project,
    *,
    track_id: str = "track-1",
    clip_id: str = "clip-1",
    prefix: str = "element",
    at: str | int | Fraction = 100,
) -> Project:
    clip = assemble_clip(
        clip_id=clip_id,
        name="Shot",
        at=_seconds(at),
        components=_components(prefix),
    )
    project.edit_timeline("timeline-1").insert_clip(track_id, clip)
    return project


def test_resolve_video_element_source_mapping() -> None:
    project = _place(_project())

    sample = resolve_element_video_sample(project, "element-v", _seconds(101))

    assert sample is not None
    assert sample.clip_id == "clip-1"
    assert sample.element_id == "element-v"
    assert sample.stream_id == "stream-v"
    assert sample.absolute_range == TimeRange(_seconds(100), _seconds(4))
    # stream-local source time, plus the presentation re-expression.
    assert sample.source_time == _seconds(3)
    assert sample.presentation_offset == _VIDEO_OFFSET
    assert sample.presentation_time == _seconds(4)


def test_resolve_returns_none_outside_the_element_absolute_range() -> None:
    project = _place(_project())

    assert resolve_element_video_sample(project, "element-v", _seconds(105)) is None
    assert resolve_element_audio_sample(project, "element-a1", _seconds(99)) is None


def test_resolve_audio_element_uses_its_own_offset() -> None:
    project = _place(_project())

    sample = resolve_element_audio_sample(project, "element-a1", _seconds(101))

    assert sample is not None
    assert sample.source_time == _seconds(2)
    assert sample.presentation_offset == _A1_OFFSET
    assert sample.presentation_time == _seconds(4)


def test_resolve_rejects_wrong_element_kind_and_unknown_id() -> None:
    project = _place(_project())

    with pytest.raises(CoreError) as wrong_kind:
        resolve_element_video_sample(project, "element-a1", _seconds(101))
    assert wrong_kind.value.code is ErrorCode.TRACK_TYPE_MISMATCH

    with pytest.raises(CoreError) as unknown:
        resolve_element_video_sample(project, "element-missing", _seconds(101))
    assert unknown.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_occluded_element_still_resolves_its_own_mapping() -> None:
    project = _project(second_track=True)
    project = _place(project, track_id="track-1", clip_id="clip-1", prefix="lower")
    project = _place(project, track_id="track-2", clip_id="clip-2", prefix="upper")

    sample = resolve_element_video_sample(project, "lower-v", _seconds(101))

    assert sample is not None
    assert sample.clip_id == "clip-1"
    assert sample.element_id == "lower-v"
    assert sample.source_time == _seconds(3)
