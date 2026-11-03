"""Explicit frame-size operations on the selected video Clips.

Owner: ``movix.app``. ``BatchFitGesture`` is the absolute form of the existing
canvas batch Transform plan: it resolves the Transform that makes one Clip's
**visible** box exactly fit or cover the canvas, and it inherits the accepted
batch policy (locked Track, invisible member, keyframe-only animation writes,
out-of-range refusal).
"""

from __future__ import annotations

from fractions import Fraction
import os
from pathlib import Path

import pytest

from movix.app import (
    BatchFitGesture,
    BatchTransformPlan,
    ClipFitMode,
    build_canvas_selection_projection,
    plan_batch_transform,
)
from movix.app.batch_transform import (
    BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME,
    BATCH_TRANSFORM_MEMBER_NOT_VISIBLE,
    BATCH_TRANSFORM_SCALE_OUT_OF_RANGE,
    BATCH_TRANSFORM_TRACK_LOCKED,
)
from movix.core import (
    AnimatableParameter,
    Clip,
    ClipAnimation,
    ClipBlendMode,
    ClipCompositing,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    ContainerStreamBinding,
    CropEffectParams,
    FrameRate,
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
from movix.core._clip import VideoElement
from movix.ui._compositing_editor import display_delta_to_fraction
from tests.core.support import video_baseline_for

_EDIT_RATE = FrameRate(25)
_PROGRAM_TIME = Time.frames(5, _EDIT_RATE)
_FULL_HD = ProgramCanvas(1_920, 1_080, Fraction(1, 1))


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _clip(
    *,
    clip_id: str,
    compositing: ClipCompositing,
    effects: tuple[ClipEffect, ...] = (),
    start: Time = Time.zero(),
) -> Clip:
    element = VideoElement(
        f"{clip_id}-element",
        "asset-1",
        "video-0",
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.zero(), Time.seconds(1)),
    )
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, Time.seconds(1)),
        elements=(element,),
        primary_element_id=element.id,
        compositing=compositing,
        effects=effects,
    )


def _project(
    directory: Path,
    *,
    canvas: ProgramCanvas = _FULL_HD,
    width: int = 1_920,
    height: int = 1_080,
    par: Fraction = Fraction(1, 1),
    rotation: int = 0,
    compositing: ClipCompositing | None = None,
    effects: tuple[ClipEffect, ...] = (),
    clip_id: str = "clip-1",
    locked: bool = False,
    start: Time = Time.zero(),
) -> Project:
    project = Project.create(
        name="Frame size fit",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(_EDIT_RATE, canvas),
    )
    media_path = directory / "clip.mov"
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(), str(media_path.resolve()).replace(os.sep, "/")
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(1),
                frame_rate=_EDIT_RATE,
                display_transform=VideoDisplayTransform(
                    rotation_degrees_cw=rotation
                ),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(1),
            frame_rate=_EDIT_RATE,
            width=width,
            height=height,
            pixel_aspect_ratio=par,
            display_transform=VideoDisplayTransform(
                rotation_degrees_cw=rotation
            ),
        ),
        confirmed_stream_ids=("video-0",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v1")
    editor.insert_clip(
        "track-v1",
        _clip(
            clip_id=clip_id,
            compositing=(
                ClipCompositing() if compositing is None else compositing
            ),
            effects=effects,
            start=start,
        ),
    )
    if locked:
        editor.set_track_locked("track-v1", True)
    return project


def _selection(project: Project, *clip_ids: str):
    return build_canvas_selection_projection(
        project,
        selected_clip_ids=clip_ids,
        primary_clip_id=clip_ids[0] if clip_ids else None,
        program_time=_PROGRAM_TIME,
        project_revision=1,
    )


def _plan(project: Project, mode: ClipFitMode, *clip_ids: str):
    return plan_batch_transform(
        _selection(project, *clip_ids), BatchFitGesture(mode)
    )


def _member(plan: object):
    assert isinstance(plan, BatchTransformPlan)
    assert len(plan.members) == 1
    return plan.members[0]


def test_fit_enlarges_a_small_source_and_centers_it(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, width=160, height=96)
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    # 1920/160 = 12 and 1080/96 = 45/4, so the height limits the fit.
    assert member.preview == ClipTransform(scale=Fraction(45, 4))
    assert member.static == ClipTransform(scale=Fraction(45, 4))


def test_fill_enlarges_until_the_canvas_is_covered(tmp_path: Path) -> None:
    project = _project(tmp_path, width=160, height=96)
    member = _member(_plan(project, ClipFitMode.FILL, "clip-1"))
    assert member.preview.scale == Fraction(12)
    assert member.preview.position_x == 0
    assert member.preview.position_y == 0


def test_fit_reduces_a_large_source(tmp_path: Path) -> None:
    project = _project(tmp_path, width=3_840, height=2_160)
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    assert member.preview.scale == Fraction(1, 2)


def test_fit_and_fill_recenter_an_off_center_object(tmp_path: Path) -> None:
    offset = ClipCompositing(
        transform=ClipTransform(
            position_x=Fraction(300),
            position_y=Fraction(-120),
            scale=Fraction(1, 2),
        )
    )
    project = _project(
        tmp_path, width=1_920, height=1_080, compositing=offset
    )
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    # 1920x1080 source at half scale is 960x540; fitting doubles it back to the
    # full canvas and the existing anchor is re-centered, not halved.
    assert member.preview.scale == Fraction(1)
    assert member.preview.position_x == 0
    assert member.preview.position_y == 0


def test_fit_uses_the_visible_box_after_crop(tmp_path: Path) -> None:
    crop = ClipEffect(
        "crop-1",
        ClipEffectKind.CROP,
        params=CropEffectParams(
            left=Fraction(0, 1),
            top=Fraction(0, 1),
            right=Fraction(1, 2),
            bottom=Fraction(0, 1),
        ),
    )
    project = _project(
        tmp_path,
        width=3_840,
        height=2_160,
        effects=(crop,),
    )
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    # The visible half (1920x2160 of the displayed 3840x2160 picture) fits at
    # exactly half scale, and the remaining picture is centered.
    assert member.preview.scale == Fraction(1, 2)
    assert member.preview.position_x == Fraction(480)
    assert member.preview.position_y == 0
    # The Crop entry itself is untouched: fitting never rewrites the stack.
    assert project.timeline.get_clip("clip-1").effects == (crop,)


def test_fit_keeps_rotation_and_uses_the_rotated_box(tmp_path: Path) -> None:
    rotated = ClipCompositing(
        transform=ClipTransform(
            scale=Fraction(1),
            rotation_degrees_cw=Fraction(90),
        )
    )
    project = _project(
        tmp_path,
        width=1_920,
        height=1_080,
        canvas=_FULL_HD,
        compositing=rotated,
    )
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    # The source is 1920x1080; after a quarter turn its box is 1080x1920, which
    # fits the canvas at 1080/1920.
    assert member.preview.rotation_degrees_cw == Fraction(90)
    assert member.preview.scale == Fraction(9, 16)
    assert member.preview.position_x == 0
    assert member.preview.position_y == 0


def test_fit_keeps_the_horizontal_mirror(tmp_path: Path) -> None:
    mirrored = ClipCompositing(
        transform=ClipTransform(mirror_horizontal=True)
    )
    project = _project(
        tmp_path, width=160, height=96, compositing=mirrored
    )
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    assert member.preview.mirror_horizontal is True
    assert member.static is not None
    assert member.static.mirror_horizontal is True


def test_fill_box_covers_the_canvas_after_crop(tmp_path: Path) -> None:
    crop = ClipEffect(
        "crop-1",
        ClipEffectKind.CROP,
        params=CropEffectParams(
            left=Fraction(1, 4),
            top=Fraction(1, 4),
            right=Fraction(1, 4),
            bottom=Fraction(1, 4),
        ),
    )
    project = _project(
        tmp_path, width=1_920, height=1_080, effects=(crop,)
    )
    plan = _plan(project, ClipFitMode.FILL, "clip-1")
    member = _member(plan)
    # The visible half-size picture (960x540 of the 1920x1080 source) covers the
    # canvas at twice its size, so both axes are covered exactly.
    assert member.preview.scale == Fraction(2)
    assert member.preview.position_x == 0
    assert member.preview.position_y == 0


def test_fit_on_an_animated_parameter_updates_the_existing_keyframe(
    tmp_path: Path,
) -> None:
    points = (
        ScalarKeyframe("kf-1", _PROGRAM_TIME, Fraction(1)),
    )
    animated = ClipCompositing(
        animation=ClipAnimation(
            scale=ParameterTrack(AnimatableParameter.SCALE, points)
        )
    )
    project = _project(
        tmp_path, width=160, height=96, compositing=animated
    )
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    # The static value is never rewritten; the keyframe on this frame is.
    assert member.static is None
    assert len(member.keyframes) == 1
    keyframe = member.keyframes[0]
    assert keyframe.parameter is AnimatableParameter.SCALE
    assert keyframe.keyframe_id == "kf-1"
    assert keyframe.value == Fraction(45, 4)
    stored = project.timeline.get_clip("clip-1")
    assert stored.compositing.transform == ClipTransform()


def test_fit_on_an_animated_parameter_without_a_keyframe_is_refused(
    tmp_path: Path,
) -> None:
    points = (
        PositionKeyframe(
            "kf-1",
            Time.zero(),
            PositionValue(Fraction(0), Fraction(0)),
        ),
    )
    animated = ClipCompositing(
        animation=ClipAnimation(
            position=ParameterTrack(AnimatableParameter.POSITION, points)
        )
    )
    project = _project(
        tmp_path, width=160, height=96, compositing=animated
    )
    assert (
        _plan(project, ClipFitMode.FIT, "clip-1")
        == BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME
    )


def test_fit_is_refused_on_a_locked_track(tmp_path: Path) -> None:
    project = _project(tmp_path, width=160, height=96, locked=True)
    assert (
        _plan(project, ClipFitMode.FIT, "clip-1")
        == BATCH_TRANSFORM_TRACK_LOCKED
    )


def test_fit_is_refused_when_the_clip_is_not_drawn_on_this_frame(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path, width=160, height=96, start=Time.seconds(4)
    )
    assert (
        _plan(project, ClipFitMode.FIT, "clip-1")
        == BATCH_TRANSFORM_MEMBER_NOT_VISIBLE
    )


def test_fit_refuses_a_scale_outside_the_core_range(tmp_path: Path) -> None:
    # A 4-pixel source in a 1920x1080 canvas would need a 270x scale.
    project = _project(tmp_path, width=4, height=2)
    assert (
        _plan(project, ClipFitMode.FIT, "clip-1")
        == BATCH_TRANSFORM_SCALE_OUT_OF_RANGE
    )


def test_fit_uses_the_canvas_par(tmp_path: Path) -> None:
    anamorphic_canvas = ProgramCanvas(1_920, 1_080, Fraction(2, 1))
    project = _project(
        tmp_path,
        canvas=anamorphic_canvas,
        width=1_920,
        height=540,
    )
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    # The canvas display grid is 3840x1080, so the 1920x540 square-pixel source
    # fits at 2 instead of the 1920x1080 pixel grid's 1.
    assert member.preview.scale == Fraction(2)


def test_fit_uses_the_source_display_orientation_and_par(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        width=1_440,
        height=1_080,
        par=Fraction(4, 3),
        rotation=90,
    )
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    # Display extent 1080x1920 inside 1920x1080: height limited to 9/16.
    assert member.preview.scale == Fraction(9, 16)


def test_fit_applies_to_every_member_of_a_selection(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, width=160, height=96)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v2", name="V2", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "track-v2",
        _clip(
            clip_id="clip-2",
            compositing=ClipCompositing(
                transform=ClipTransform(scale=Fraction(2))
            ),
        ),
    )
    plan = _plan(project, ClipFitMode.FILL, "clip-1", "clip-2")
    assert isinstance(plan, BatchTransformPlan)
    assert plan.clip_ids == ("clip-1", "clip-2")
    for member in plan.members:
        assert member.preview.scale == Fraction(12)
        assert member.preview.position_x == 0
        assert member.preview.position_y == 0


def test_fit_plan_is_empty_when_the_composition_already_matches(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, width=1_920, height=1_080)
    plan = _plan(project, ClipFitMode.FIT, "clip-1")
    assert isinstance(plan, BatchTransformPlan)
    assert plan.is_empty


def test_animated_fit_plan_is_not_empty(tmp_path: Path) -> None:
    points = (ScalarKeyframe("kf-1", _PROGRAM_TIME, Fraction(1)),)
    animated = ClipCompositing(
        animation=ClipAnimation(
            scale=ParameterTrack(AnimatableParameter.SCALE, points)
        )
    )
    project = _project(
        tmp_path, width=160, height=96, compositing=animated
    )
    plan = _plan(project, ClipFitMode.FIT, "clip-1")
    assert isinstance(plan, BatchTransformPlan)
    assert not plan.is_empty


@pytest.mark.parametrize(
    "mode", [ClipFitMode.FIT, ClipFitMode.FILL]
)
def test_gesture_rejects_an_unknown_mode(mode: ClipFitMode) -> None:
    assert isinstance(BatchFitGesture(mode).mode, ClipFitMode)
    with pytest.raises(TypeError):
        BatchFitGesture("fit")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Fill must cover the canvas with the *picture*, not with its bound
# ---------------------------------------------------------------------------


def _visible_quad(
    project: Project,
    transform: ClipTransform,
    *,
    clip_id: str = "clip-1",
):
    """Return the visible quad for one candidate Transform, in display pixels."""

    from movix.app.clip_compositing import _build_clip_projection
    from movix.ui._compositing_editor import visible_quad_display

    clip = project.timeline.get_clip(clip_id)
    track = project.timeline.find_track_for_clip(clip_id)
    projection = _build_clip_projection(
        project,
        clip,
        track,
        1,
        local_time=Time.zero(),
        transform=transform,
    )
    assert projection is not None
    quad = visible_quad_display(projection, local_time=Time.zero())
    assert len(quad) == 4
    return quad


def _canvas_corners(project: Project) -> tuple[tuple[float, float], ...]:
    from movix.ui._compositing_editor import canvas_display_extent

    width, height = canvas_display_extent(
        project.sequence.program_settings.canvas
    )
    return (
        (0.0, 0.0),
        (float(width), 0.0),
        (float(width), float(height)),
        (0.0, float(height)),
    )


def _inside_convex_quad(
    quad: tuple[tuple[float, float], ...],
    point: tuple[float, float],
    *,
    tolerance: float = 1e-6,
) -> bool:
    """True when ``point`` is inside (or on) the convex quad ``TL,TR,BR,BL``."""

    crosses = []
    for index in range(4):
        ax, ay = quad[index]
        bx, by = quad[(index + 1) % 4]
        crosses.append(
            (bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)
        )
    return all(value >= -tolerance for value in crosses) or all(
        value <= tolerance for value in crosses
    )


def _outside_corners(
    project: Project, transform: ClipTransform
) -> list[tuple[float, float]]:
    quad = _visible_quad(project, transform)
    return [
        corner
        for corner in _canvas_corners(project)
        if not _inside_convex_quad(quad, corner)
    ]


def _bounds_factor(project: Project, transform: ClipTransform) -> float:
    """The pre-repair axis-aligned fill factor (the rejected basis)."""

    from movix.ui._compositing_editor import canvas_display_extent

    quad = _visible_quad(project, transform)
    xs = [point[0] for point in quad]
    ys = [point[1] for point in quad]
    width, height = canvas_display_extent(
        project.sequence.program_settings.canvas
    )
    return max(
        float(width) / (max(xs) - min(xs)),
        float(height) / (max(ys) - min(ys)),
    )


def _rotated(degrees: int | Fraction) -> ClipCompositing:
    return ClipCompositing(
        transform=ClipTransform(rotation_degrees_cw=Fraction(degrees))
    )


@pytest.mark.parametrize("degrees", [30, 45, 60, 135])
def test_fill_covers_every_canvas_corner_at_arbitrary_rotation(
    tmp_path: Path,
    degrees: int,
) -> None:
    """A rotated picture covering the canvas is asserted at the canvas corners.

    The pre-repair basis (the axis-aligned bound) covered the canvas while the
    picture did not: at 45 degrees a 1920x1080 picture in a 1920x1080 canvas
    received ``scale ~ 0.905`` and all four corners stayed outside. The repair
    must place every canvas corner inside the transformed picture.
    """

    project = _project(
        tmp_path, width=1_920, height=1_080, compositing=_rotated(degrees)
    )
    member = _member(_plan(project, ClipFitMode.FILL, "clip-1"))
    candidate = member.preview
    # Only scale/position may change: the authored rotation survives.
    assert candidate.rotation_degrees_cw == Fraction(degrees)
    assert _outside_corners(project, candidate) == []
    # And it is a genuine cover, not an arbitrary blow-up: with a centered
    # picture the axis-aligned extents exceed the canvas on both axes.
    quad = _visible_quad(project, candidate)
    xs = [point[0] for point in quad]
    ys = [point[1] for point in quad]
    assert min(xs) <= 1e-6 and max(xs) >= 1_920 - 1e-6
    assert min(ys) <= 1e-6 and max(ys) >= 1_080 - 1e-6


@pytest.mark.parametrize("degrees", [30, 45])
def test_fill_at_rotation_is_larger_than_the_axis_aligned_basis(
    tmp_path: Path,
    degrees: int,
) -> None:
    """The repaired factor is strictly larger than the bound-based factor."""

    project = _project(
        tmp_path, width=1_920, height=1_080, compositing=_rotated(degrees)
    )
    rejected = _bounds_factor(
        project, ClipTransform(rotation_degrees_cw=Fraction(degrees))
    )
    member = _member(_plan(project, ClipFitMode.FILL, "clip-1"))
    assert float(member.preview.scale) > rejected + 1e-3
    # At the rejected factor the picture really does leave the canvas open.
    rejected_transform = ClipTransform(
        scale=display_delta_to_fraction(rejected),
        rotation_degrees_cw=Fraction(degrees),
    )
    assert _outside_corners(project, rejected_transform) != []


def test_fill_at_45_degrees_reports_the_expected_covering_scale(
    tmp_path: Path,
) -> None:
    """Pin the actual value: the 45 degree cover of a 16:9 canvas."""

    project = _project(
        tmp_path, width=1_920, height=1_080, compositing=_rotated(45)
    )
    member = _member(_plan(project, ClipFitMode.FILL, "clip-1"))
    # max((1920 + 1080) * sqrt(2)/2 / 1920, the same / 1080) = 25*sqrt(2)/18.
    assert float(member.preview.scale) == pytest.approx(
        25 * 2 ** 0.5 / 18, abs=1e-5
    )
    assert member.preview.position_x == 0
    assert member.preview.position_y == 0


def test_fill_covers_with_crop_rotation_and_asymmetric_window(
    tmp_path: Path,
) -> None:
    """Crop is part of the covered picture, and its offset is re-centered."""

    crop = ClipEffect(
        "crop-1",
        ClipEffectKind.CROP,
        params=CropEffectParams(
            left=Fraction(0, 1),
            top=Fraction(0, 1),
            right=Fraction(1, 2),
            bottom=Fraction(1, 4),
        ),
    )
    project = _project(
        tmp_path,
        width=3_840,
        height=2_160,
        effects=(crop,),
        compositing=_rotated(30),
    )
    member = _member(_plan(project, ClipFitMode.FILL, "clip-1"))
    candidate = member.preview
    assert candidate.rotation_degrees_cw == Fraction(30)
    assert _outside_corners(project, candidate) == []
    # The visible picture is centered on the canvas, so its center coincides
    # with the canvas center even though the Crop window is asymmetric.
    quad = _visible_quad(project, candidate)
    assert sum(point[0] for point in quad) / 4 == pytest.approx(960.0, abs=1e-6)
    assert sum(point[1] for point in quad) / 4 == pytest.approx(540.0, abs=1e-6)
    # The Crop entry itself is untouched.
    assert project.timeline.get_clip("clip-1").effects == (crop,)


def test_fill_covers_a_mirrored_rotated_picture(tmp_path: Path) -> None:
    mirrored = ClipCompositing(
        transform=ClipTransform(
            rotation_degrees_cw=Fraction(45), mirror_horizontal=True
        )
    )
    project = _project(
        tmp_path, width=1_920, height=1_080, compositing=mirrored
    )
    member = _member(_plan(project, ClipFitMode.FILL, "clip-1"))
    assert member.preview.mirror_horizontal is True
    assert member.preview.rotation_degrees_cw == Fraction(45)
    assert _outside_corners(project, member.preview) == []


def test_fill_covers_with_a_rotated_anamorphic_source(tmp_path: Path) -> None:
    """Source display direction and PAR are already inside the visible quad."""

    project = _project(
        tmp_path,
        width=1_920,
        height=1_080,
        par=Fraction(2, 1),
        rotation=90,
        compositing=_rotated(30),
    )
    # The display extent of that source is 1080 x 3840; the canvas stays
    # 1920x1080, and the Clip rotation is an additional 30 degrees.
    member = _member(_plan(project, ClipFitMode.FILL, "clip-1"))
    assert _outside_corners(project, member.preview) == []


@pytest.mark.parametrize("degrees", [0, 30, 45, 90])
def test_fit_geometry_is_unchanged_by_the_fill_repair(
    tmp_path: Path,
    degrees: int,
) -> None:
    """FIT keeps its semantics: the whole visible picture stays inside."""

    project = _project(
        tmp_path, width=1_920, height=1_080, compositing=_rotated(degrees)
    )
    member = _member(_plan(project, ClipFitMode.FIT, "clip-1"))
    quad = _visible_quad(project, member.preview)
    width, height = 1_920.0, 1_080.0
    for x, y in quad:
        assert -1e-6 <= x <= width + 1e-6, (degrees, x, y)
        assert -1e-6 <= y <= height + 1e-6, (degrees, x, y)
    # The bound-based fit factor is unchanged by the repair.
    xs = [point[0] for point in quad]
    ys = [point[1] for point in quad]
    assert (max(xs) - min(xs)) <= width + 1e-6
    assert (max(ys) - min(ys)) <= height + 1e-6


def test_fill_out_of_range_scale_is_refused_with_zero_side_effects(
    tmp_path: Path,
) -> None:
    """A rotated tiny source would need far more than 10000%; it is refused."""

    project = _project(tmp_path, width=8, height=4, compositing=_rotated(45))
    before = project.timeline.get_clip("clip-1").compositing
    assert (
        _plan(project, ClipFitMode.FILL, "clip-1")
        == BATCH_TRANSFORM_SCALE_OUT_OF_RANGE
    )
    assert project.timeline.get_clip("clip-1").compositing == before


def test_fill_candidate_keeps_the_authored_fields(tmp_path: Path) -> None:
    """Opacity, blend, Crop and mirror are never rewritten by the plan."""

    crop = ClipEffect(
        "crop-1",
        ClipEffectKind.CROP,
        params=CropEffectParams(right=Fraction(1, 4)),
    )
    author = ClipCompositing(
        transform=ClipTransform(
            position_x=Fraction(25),
            rotation_degrees_cw=Fraction(30),
            mirror_horizontal=True,
        ),
        opacity=Fraction(1, 3),
        blend_mode=ClipBlendMode.MULTIPLY,
    )
    project = _project(
        tmp_path,
        width=1_920,
        height=1_080,
        compositing=author,
        effects=(crop,),
    )
    member = _member(_plan(project, ClipFitMode.FILL, "clip-1"))
    stored = project.timeline.get_clip("clip-1")
    assert stored.compositing.opacity == Fraction(1, 3)
    assert stored.compositing.blend_mode is ClipBlendMode.MULTIPLY
    assert stored.effects == (crop,)
    assert member.preview.mirror_horizontal is True
    assert member.preview.rotation_degrees_cw == Fraction(30)
    assert _outside_corners(project, member.preview) == []
