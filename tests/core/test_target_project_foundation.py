from dataclasses import fields
from fractions import Fraction
from inspect import signature

import pytest

from movix.core import (
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    Project,
    Time,
    TimeRange,
    TrackKind,
    Timeline,
    TimelineEditor,
    VideoStream,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor


def make_settings(rate: FrameRate = FrameRate(30, 1)) -> ProgramSettings:
    return ProgramSettings(
        edit_rate=rate,
        canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def make_project(rate: FrameRate = FrameRate(30, 1)) -> Project:
    return Project.create(
        name="Target",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=make_settings(rate),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
        metadata={"movix.project": {"z": 2, "a": 1}},
    )


def test_target_project_has_exact_single_sequence_and_graph_shape() -> None:
    project = make_project()

    assert project.get_sequence("sequence-1") is project.sequence
    assert project.get_timeline("timeline-1") is project.timeline
    assert project.sequence.timeline_id == project.timeline.id
    assert not hasattr(project, "sequences")
    assert not hasattr(project, "timelines")
    assert not hasattr(project, "main_timeline_id")

    with pytest.raises(CoreError) as sequence_error:
        project.get_sequence("missing")
    with pytest.raises(CoreError) as timeline_error:
        project.get_timeline("missing")
    assert sequence_error.value.code == ErrorCode.ENTITY_NOT_FOUND
    assert timeline_error.value.code == ErrorCode.ENTITY_NOT_FOUND


def test_target_timeline_has_no_rate_entry_or_projection() -> None:
    timeline = make_project().timeline

    assert tuple(field.name for field in fields(Timeline)) == (
        "id",
        "name",
        "tracks",
        "av_clip_links",
        "_metadata",
    )
    assert "edit_rate" not in signature(Timeline).parameters
    assert not hasattr(timeline, "edit_rate")
    assert "edit_rate" not in vars(Timeline)


def test_target_editor_keeps_only_exact_project_and_timeline_identity() -> None:
    project = make_project()
    editor = project.edit_timeline(project.timeline.id)

    assert isinstance(editor, TimelineEditor)
    assert editor.timeline is project.timeline
    assert vars(editor) == {
        "_project": project,
        "_timeline_id": project.timeline.id,
    }


def test_target_editor_reloads_program_rate_for_each_validation() -> None:
    project = make_project(FrameRate(30, 1))
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="subtitle-1",
        name="S1",
        kind=TrackKind.SUBTITLE,
    )

    project._replace_program_settings(make_settings(FrameRate(25, 1)))

    with pytest.raises(CoreError) as raised:
        editor.insert_text_clip(
            track_id="subtitle-1",
            text="not on the new grid",
            timeline_range=TimeRange(Time.zero(), Time.frames(1, FrameRate(30, 1))),
            clip_id="text-1",
        )
    assert raised.value.code == ErrorCode.FRAME_MISALIGNED
    assert project.timeline.get_track("subtitle-1").items == ()


@pytest.mark.parametrize(
    ("edit_rate", "expected_error"),
    ((FrameRate(30, 1), None), (FrameRate(25, 1), ErrorCode.CONFORM_REQUIRED)),
)
def test_target_editor_uses_program_rate_for_video_conform(
    edit_rate: FrameRate,
    expected_error: ErrorCode | None,
) -> None:
    project = make_project(edit_rate)
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/camera.mov",
        ),
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(10),
                frame_rate=FrameRate(30, 1),
            ),
        ),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="video-track", name="V1", kind=TrackKind.VIDEO)

    operation = lambda: editor.insert_media_clip(
        track_id="video-track",
        asset_id="asset-1",
        stream_id="video-1",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        conform=ConformPolicy.NONE,
        clip_id="clip-1",
    )
    if expected_error is None:
        assert operation().id == "clip-1"
    else:
        with pytest.raises(CoreError) as raised:
            operation()
        assert raised.value.code == expected_error
        assert project.timeline.get_track("video-track").items == ()


def test_target_program_settings_replacement_is_atomic() -> None:
    project = make_project(FrameRate(30, 1))
    editor = project.edit_timeline("timeline-1")
    editor.add_track(
        track_id="subtitle-1", name="S1", kind=TrackKind.SUBTITLE
    )
    editor.insert_text_clip(
        track_id="subtitle-1",
        text="one frame",
        timeline_range=TimeRange(Time.zero(), Time.frames(1, FrameRate(30, 1))),
        clip_id="text-1",
    )
    before_sequence = project.sequence
    before_timeline = project.timeline

    with pytest.raises(CoreError) as raised:
        project._replace_program_settings(make_settings(FrameRate(25, 1)))

    assert raised.value.code == ErrorCode.FRAME_MISALIGNED
    assert project.sequence is before_sequence
    assert project.timeline is before_timeline
