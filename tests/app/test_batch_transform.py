"""FXK-UC-003: the canvas batch Transform plan and its policy.

Owner: ``movix.app``. These tests are pure Python: they build a real Core
Project, publish the canvas selection projection from it, and assert the plan a
gesture produces. The persistent effect of that plan (one transaction, one
Undo, Save/Reopen) is covered by the Workspace semantic tests.
"""

from __future__ import annotations

from fractions import Fraction
import os
from pathlib import Path

import pytest

from movix.app import (
    BatchRotateGesture,
    BatchScaleGesture,
    BatchTranslateGesture,
    build_canvas_selection_projection,
    plan_batch_transform,
)
from movix.app.batch_transform import (
    BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME,
    BATCH_TRANSFORM_MEMBER_NOT_VISIBLE,
    BATCH_TRANSFORM_NO_TARGET,
    BATCH_TRANSFORM_POSITION_OUT_OF_RANGE,
    BATCH_TRANSFORM_SCALE_OUT_OF_RANGE,
    BATCH_TRANSFORM_TRACK_LOCKED,
)
from movix.core import (
    AnimatableParameter,
    ClipAnimation,
    ClipCompositing,
    ClipTransform,
    ContainerStreamBinding,
    FrameRate,
    KeyframeInterpolation,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ParameterTrack,
    PositionKeyframe,
    PositionValue,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ScalarKeyframe,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._clip import Clip, VideoElement
from tests.preflight.expected_media_support import (
    expected_media_baseline,
)

_EDIT_RATE = FrameRate(25)
_PROGRAM_TIME = Time.frames(5, _EDIT_RATE)
_LOCAL_TIME = Time.frames(5, _EDIT_RATE)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _project(
    directory: Path,
    *,
    first: ClipCompositing = ClipCompositing(),
    second: ClipCompositing = ClipCompositing(),
    lock_second: bool = False,
    second_range: TimeRange | None = None,
) -> Project:
    project = Project.create(
        name="Batch transform",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    media_path = directory / "clip.mov"
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media_path.resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(1),
                frame_rate=_EDIT_RATE,
                display_transform=VideoDisplayTransform(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        expected_media_baseline=expected_media_baseline(),
        confirmed_stream_ids=("video-0",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v1")
    editor.add_track(track_id="track-v2", name="V2", kind=TrackKind.MEDIA)
    for clip_id, track_id, compositing, timeline_range in (
        (
            "clip-v1",
            "track-v1",
            first,
            TimeRange(Time.zero(), Time.seconds(1)),
        ),
        (
            "clip-v2",
            "track-v2",
            second,
            second_range or TimeRange(Time.zero(), Time.seconds(1)),
        ),
    ):
        element = VideoElement(
            f"{clip_id}-element",
            "asset-1",
            "video-0",
            TimeRange(Time.zero(), Time.seconds(1)),
            TimeRange(Time.zero(), Time.seconds(1)),
        )
        editor.insert_clip(
            track_id,
            Clip(
                id=clip_id,
                name=clip_id,
                timeline_range=timeline_range,
                elements=(element,),
                primary_element_id=element.id,
                compositing=compositing,
            ),
        )
    if lock_second:
        editor.set_track_locked("track-v2", True)
    return project


def _half_scale(x: Fraction) -> ClipCompositing:
    return ClipCompositing(
        transform=ClipTransform(
            position_x=x,
            position_y=Fraction(0),
            scale=Fraction(1, 2),
            rotation_degrees_cw=Fraction(0),
        )
    )


def _selection(
    project: Project,
    *,
    selected: tuple[str, ...] = ("clip-v1", "clip-v2"),
    primary: str | None = "clip-v1",
    program_time: Time = _PROGRAM_TIME,
):
    return build_canvas_selection_projection(
        project,
        selected_clip_ids=selected,
        primary_clip_id=primary,
        program_time=program_time,
        project_revision=7,
    )


def _animated_position(*, at: Time, extra: bool = True) -> ClipCompositing:
    points = [
        PositionKeyframe(
            "kf-1", at, PositionValue(Fraction(100), Fraction(0))
        )
    ]
    if extra:
        points.append(
            PositionKeyframe(
                "kf-0", Time.zero(), PositionValue(Fraction(0), Fraction(0))
            )
        )
    ordered = tuple(sorted(points, key=lambda item: item.time))
    return ClipCompositing(
        animation=ClipAnimation(
            position=ParameterTrack(AnimatableParameter.POSITION, ordered)
        )
    )


def test_canvas_selection_lists_drawn_objects_and_membership(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        first=_half_scale(Fraction(-480)),
        second=_half_scale(Fraction(480)),
    )

    selection = _selection(project)

    assert [item.clip_id for item in selection.objects] == [
        "clip-v1",
        "clip-v2",
    ]
    assert selection.selected_clip_ids == ("clip-v1", "clip-v2")
    assert selection.primary_clip_id == "clip-v1"
    assert selection.inactive_selected_clip_ids == ()
    assert selection.selection_bounds() == (0.0, 270.0, 1_920.0, 810.0)


def test_canvas_selection_reports_a_selected_but_inactive_video_clip(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        second_range=TimeRange(Time.seconds(1), Time.seconds(1)),
    )

    selection = _selection(project)

    assert [item.clip_id for item in selection.objects] == ["clip-v1"]
    assert selection.inactive_selected_clip_ids == ("clip-v2",)


def test_translate_moves_every_member_by_the_same_exact_offset(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        first=_half_scale(Fraction(-480)),
        second=_half_scale(Fraction(480)),
    )

    plan = plan_batch_transform(
        _selection(project),
        BatchTranslateGesture(Fraction(100), Fraction(-50)),
    )

    assert not isinstance(plan, str)
    assert plan.clip_ids == ("clip-v1", "clip-v2")
    first, second = plan.members
    assert first.static == first.preview == ClipTransform(
        position_x=Fraction(-380),
        position_y=Fraction(-50),
        scale=Fraction(1, 2),
        rotation_degrees_cw=Fraction(0),
    )
    assert second.static == second.preview == ClipTransform(
        position_x=Fraction(580),
        position_y=Fraction(-50),
        scale=Fraction(1, 2),
        rotation_degrees_cw=Fraction(0),
    )
    assert first.keyframes == () and second.keyframes == ()


def test_scale_scales_members_about_the_shared_boundary_center(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        first=_half_scale(Fraction(-480)),
        second=_half_scale(Fraction(480)),
    )

    plan = plan_batch_transform(
        _selection(project), BatchScaleGesture(Fraction(2))
    )

    assert not isinstance(plan, str)
    first, second = plan.members
    assert first.preview == ClipTransform(
        position_x=Fraction(-960),
        position_y=Fraction(0),
        scale=Fraction(1),
        rotation_degrees_cw=Fraction(0),
    )
    assert second.preview == ClipTransform(
        position_x=Fraction(960),
        position_y=Fraction(0),
        scale=Fraction(1),
        rotation_degrees_cw=Fraction(0),
    )


def test_rotate_turns_members_around_the_shared_center(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        first=_half_scale(Fraction(-480)),
        second=_half_scale(Fraction(480)),
    )

    plan = plan_batch_transform(
        _selection(project), BatchRotateGesture(Fraction(90))
    )

    assert not isinstance(plan, str)
    first, second = plan.members
    assert first.preview == ClipTransform(
        position_x=Fraction(0),
        position_y=Fraction(-480),
        scale=Fraction(1, 2),
        rotation_degrees_cw=Fraction(90),
    )
    assert second.preview == ClipTransform(
        position_x=Fraction(0),
        position_y=Fraction(480),
        scale=Fraction(1, 2),
        rotation_degrees_cw=Fraction(90),
    )


def test_rotation_candidates_stay_in_the_canonical_range(
    tmp_path: Path,
) -> None:
    rotated = ClipCompositing(
        transform=ClipTransform(rotation_degrees_cw=Fraction(350))
    )
    project = _project(tmp_path, first=rotated)

    plan = plan_batch_transform(
        _selection(project, selected=("clip-v1",), primary="clip-v1"),
        BatchRotateGesture(Fraction(20)),
    )

    assert not isinstance(plan, str)
    assert plan.members[0].preview.rotation_degrees_cw == Fraction(10)


def test_locked_track_refuses_the_whole_group(tmp_path: Path) -> None:
    project = _project(tmp_path, lock_second=True)

    plan = plan_batch_transform(
        _selection(project),
        BatchTranslateGesture(Fraction(10), Fraction(0)),
    )

    assert plan == BATCH_TRANSFORM_TRACK_LOCKED


def test_invisible_member_refuses_the_whole_group(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        second_range=TimeRange(Time.seconds(1), Time.seconds(1)),
    )

    plan = plan_batch_transform(
        _selection(project),
        BatchTranslateGesture(Fraction(10), Fraction(0)),
    )

    assert plan == BATCH_TRANSFORM_MEMBER_NOT_VISIBLE


def test_empty_selection_has_no_target(tmp_path: Path) -> None:
    project = _project(tmp_path)

    plan = plan_batch_transform(
        _selection(project, selected=(), primary=None),
        BatchTranslateGesture(Fraction(10), Fraction(0)),
    )

    assert plan == BATCH_TRANSFORM_NO_TARGET


def test_animated_member_without_a_point_refuses_the_whole_group(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        first=_animated_position(at=Time.frames(20, _EDIT_RATE)),
        second=ClipCompositing(),
    )

    plan = plan_batch_transform(
        _selection(project),
        BatchTranslateGesture(Fraction(10), Fraction(0)),
    )

    assert plan == BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME


def test_animated_member_with_a_point_updates_that_point_only(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        first=_animated_position(at=_LOCAL_TIME),
        second=ClipCompositing(),
    )

    selection = _selection(project)
    assert selection.objects[0].transform.position_x == Fraction(100)

    plan = plan_batch_transform(
        selection, BatchTranslateGesture(Fraction(10), Fraction(20))
    )

    assert not isinstance(plan, str)
    first, second = plan.members
    # The evaluated position is what the user sees and drags; the animated
    # parameter writes its existing point and leaves the static value alone.
    assert first.preview == ClipTransform(
        position_x=Fraction(110),
        position_y=Fraction(20),
        scale=Fraction(1),
        rotation_degrees_cw=Fraction(0),
    )
    assert first.static is None
    assert len(first.keyframes) == 1
    update = first.keyframes[0]
    assert update.parameter is AnimatableParameter.POSITION
    assert update.keyframe_id == "kf-1"
    assert update.value == PositionValue(Fraction(110), Fraction(20))
    # A static member still writes its own persistent Transform.
    assert second.static == second.preview == ClipTransform(
        position_x=Fraction(10),
        position_y=Fraction(20),
        scale=Fraction(1),
        rotation_degrees_cw=Fraction(0),
    )
    assert second.keyframes == ()


def test_animated_scale_member_updates_its_own_point(
    tmp_path: Path,
) -> None:
    animated = ClipCompositing(
        animation=ClipAnimation(
            scale=ParameterTrack(
                AnimatableParameter.SCALE,
                (
                    ScalarKeyframe(
                        "kf-scale",
                        _LOCAL_TIME,
                        Fraction(1, 2),
                        KeyframeInterpolation.LINEAR,
                    ),
                ),
            )
        )
    )
    project = _project(tmp_path, first=animated)

    plan = plan_batch_transform(
        _selection(project, selected=("clip-v1",), primary="clip-v1"),
        BatchScaleGesture(Fraction(2)),
    )

    assert not isinstance(plan, str)
    member = plan.members[0]
    assert member.static is None
    assert len(member.keyframes) == 1
    update = member.keyframes[0]
    assert update.parameter is AnimatableParameter.SCALE
    assert update.keyframe_id == "kf-scale"
    assert update.value == Fraction(1)
    assert member.preview.scale == Fraction(1)


def test_out_of_range_scale_candidate_is_refused(tmp_path: Path) -> None:
    project = _project(tmp_path, first=_half_scale(Fraction(0)))

    plan = plan_batch_transform(
        _selection(project, selected=("clip-v1",), primary="clip-v1"),
        BatchScaleGesture(Fraction(1000)),
    )

    assert plan == BATCH_TRANSFORM_SCALE_OUT_OF_RANGE


def test_out_of_range_position_candidate_is_refused(tmp_path: Path) -> None:
    project = _project(tmp_path, first=_half_scale(Fraction(0)))

    plan = plan_batch_transform(
        _selection(project, selected=("clip-v1",), primary="clip-v1"),
        BatchTranslateGesture(Fraction(200_000), Fraction(0)),
    )

    assert plan == BATCH_TRANSFORM_POSITION_OUT_OF_RANGE


@pytest.mark.parametrize(
    ("field_name", "value"),
    (("delta_x", 1.0), ("delta_y", True)),
)
def test_translate_gesture_requires_exact_fractions(
    field_name: str, value: object
) -> None:
    values = {"delta_x": Fraction(0), "delta_y": Fraction(0)}
    values[field_name] = value
    with pytest.raises(TypeError):
        BatchTranslateGesture(**values)


def test_scale_gesture_requires_a_positive_factor() -> None:
    with pytest.raises(ValueError):
        BatchScaleGesture(Fraction(0))
