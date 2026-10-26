"""Pure geometry for the Program Monitor composition overlay.

Owner: ``movix.ui`` (test-only). These are deterministic unit tests for the
display-pixel geometry that maps the Clip-owned :class:`ClipTransform` to
on-screen frame corners; no Qt and no Project state are involved.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from movix.core import (
    ClipBlendMode,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    ProgramCanvas,
    Time,
    VideoDisplayTransform,
)
from movix.ui._compositing_editor import (
    CROP_DRAG_INVALID,
    CROP_HANDLE_NAMES,
    ClipCompositingEditorProjection,
    canvas_display_extent,
    composition_corners,
    crop_entry_window,
    crop_handle_display_points,
    crop_insets_from_display_point,
    crop_window_display_points,
    display_point_in_quad,
    display_point_to_source_normalized,
    effect_crop_window,
    rectangle_scale_from_corner,
    source_center_display,
    source_display_extent,
    visible_quad_display,
)


def _projection(
    transform: ClipTransform,
    *,
    source_width: Fraction = Fraction(1920),
    source_height: Fraction = Fraction(1080),
    canvas: ProgramCanvas | None = None,
) -> ClipCompositingEditorProjection:
    return ClipCompositingEditorProjection(
        clip_id="clip-1",
        sequence_id="sequence-1",
        project_revision=3,
        transform=transform,
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
        source_display_width=source_width,
        source_display_height=source_height,
        canvas=canvas or ProgramCanvas(1920, 1080, Fraction(1, 1)),
    )


def test_source_display_extent_applies_par_once_on_the_display_axis() -> None:
    assert source_display_extent(
        1920, 1080, Fraction(1, 1), VideoDisplayTransform()
    ) == (Fraction(1920), Fraction(1080))
    # 90-degree display rotation swaps the raster axes; PAR then scales the
    # display height (the original horizontal axis).
    assert source_display_extent(
        1920, 1080, Fraction(2, 1), VideoDisplayTransform(rotation_degrees_cw=90)
    ) == (Fraction(1080), Fraction(3840))


def test_identity_transform_corners_are_centered_and_unscaled() -> None:
    corners = composition_corners(_projection(ClipTransform()))
    assert corners == (
        (0.0, 0.0),
        (1920.0, 0.0),
        (1920.0, 1080.0),
        (0.0, 1080.0),
    )


def test_integer_translation_shifts_the_frame_exactly() -> None:
    transform = ClipTransform(
        position_x=Fraction(100),
        position_y=Fraction(-50),
    )
    corners = composition_corners(_projection(transform))
    assert corners[0] == (100.0, -50.0)
    assert corners[2] == (2020.0, 1030.0)


def test_quarter_turn_rotation_matches_the_compositor_convention() -> None:
    transform = ClipTransform(rotation_degrees_cw=Fraction(90))
    corners = composition_corners(_projection(transform))
    # Forward: p = center + R(theta) * (s - source_center).
    center = source_center_display(_projection(transform))
    assert center == (960.0, 540.0)
    # TL local (-960, -540) rotates to (540, -960).
    assert corners[0] == pytest.approx((1500.0, -420.0))
    assert corners[2] == pytest.approx((420.0, 1500.0))


def test_scale_expands_around_the_source_center() -> None:
    transform = ClipTransform(scale=Fraction(2))
    corners = composition_corners(_projection(transform))
    assert corners[0] == (-960.0, -540.0)
    assert corners[2] == (2880.0, 1620.0)


def test_corner_scale_is_anchored_at_the_frame_center() -> None:
    projection = _projection(ClipTransform())
    # Dragging the TL handle to twice its vector length doubles the scale.
    scale = rectangle_scale_from_corner(
        projection,
        corner_index=0,
        display_x=960.0 + 2.0 * (0.0 - 960.0),
        display_y=540.0 + 2.0 * (0.0 - 540.0),
    )
    assert scale == Fraction(2)


def test_canvas_display_extent_applies_par() -> None:
    assert canvas_display_extent(
        ProgramCanvas(1920, 1080, Fraction(3, 2))
    ) == (Fraction(2880), Fraction(1080))


def test_crop_window_maps_through_scale_rotation_and_position() -> None:
    transform = ClipTransform(
        position_x=Fraction(20),
        position_y=Fraction(-10),
        scale=Fraction(1, 2),
        rotation_degrees_cw=Fraction(0),
    )
    projection = _projection(transform)
    params = CropEffectParams(
        left=Fraction(1, 4),
        top=Fraction(1, 8),
        right=Fraction(1, 4),
        bottom=Fraction(1, 8),
    )
    assert crop_entry_window(params) == (
        Fraction(1, 4),
        Fraction(1, 8),
        Fraction(3, 4),
        Fraction(7, 8),
    )
    # The source is 1920x1080 shown at half scale, centered at (980, 530).
    corners = crop_window_display_points(projection, params)
    assert corners[0] == pytest.approx((740.0, 327.5))
    assert corners[2] == pytest.approx((1220.0, 732.5))
    handles = crop_handle_display_points(projection, params)
    assert tuple(name for name, _x, _y in handles) == CROP_HANDLE_NAMES
    by_name = {name: (x, y) for name, x, y in handles}
    assert by_name["left"] == pytest.approx((740.0, 530.0))
    assert by_name["bottom_right"] == pytest.approx((1220.0, 732.5))


def test_crop_handle_round_trip_survives_rotation_scale_and_par() -> None:
    """Every handle maps forward and back through the same exact geometry."""

    transform = ClipTransform(
        position_x=Fraction(37, 2),
        position_y=Fraction(-13),
        scale=Fraction(3, 2),
        rotation_degrees_cw=Fraction(37),
    )
    projection = _projection(
        transform,
        source_width=Fraction(160) * Fraction(3, 2),
        source_height=Fraction(96),
    )
    params = CropEffectParams(
        left=Fraction(1, 10),
        top=Fraction(1, 8),
        right=Fraction(1, 20),
        bottom=Fraction(3, 20),
    )
    for name, display_x, display_y in crop_handle_display_points(
        projection, params
    ):
        normalized_x, normalized_y = display_point_to_source_normalized(
            projection, display_x, display_y
        )
        # The forward point of the matching inset is recovered within the
        # exact-Fraction resolution used by the drag.
        expected = crop_entry_window(params)
        if name in ("left", "top_left", "bottom_left"):
            assert normalized_x == pytest.approx(float(expected[0]))
        if name in ("right", "top_right", "bottom_right"):
            assert normalized_x == pytest.approx(float(expected[2]))
        if name in ("top", "top_left", "top_right"):
            assert normalized_y == pytest.approx(float(expected[1]))
        if name in ("bottom", "bottom_left", "bottom_right"):
            assert normalized_y == pytest.approx(float(expected[3]))
        candidate = crop_insets_from_display_point(
            projection,
            params,
            handle=name,
            display_x=display_x,
            display_y=display_y,
        )
        assert isinstance(candidate, CropEffectParams)
        assert candidate == params


def test_edge_drag_changes_only_its_own_inset() -> None:
    projection = _projection(ClipTransform())
    params = CropEffectParams(left=Fraction(1, 4))
    # Drag the left edge to 3/4 of the source width, i.e. left inset 3/4.
    candidate = crop_insets_from_display_point(
        projection,
        params,
        handle="left",
        display_x=0.75 * 1920.0,
        display_y=540.0,
    )
    assert candidate == CropEffectParams(left=Fraction(3, 4))
    # Top/bottom/right insets are untouched by a left edge drag.
    assert isinstance(candidate, CropEffectParams)
    assert candidate.top == params.top
    assert candidate.right == params.right
    assert candidate.bottom == params.bottom


def test_crop_drag_refuses_a_window_without_visible_pixels() -> None:
    projection = _projection(ClipTransform())
    params = CropEffectParams()
    candidate = crop_insets_from_display_point(
        projection,
        params,
        handle="left",
        display_x=1920.0,
        display_y=540.0,
    )
    assert candidate == CROP_DRAG_INVALID
    candidate = crop_insets_from_display_point(
        projection,
        params,
        handle="top",
        display_x=960.0,
        display_y=1080.0,
    )
    assert candidate == CROP_DRAG_INVALID


def test_crop_drag_clamps_the_pointer_to_the_source_rectangle() -> None:
    projection = _projection(ClipTransform())
    params = CropEffectParams(left=Fraction(1, 4), top=Fraction(1, 4))
    candidate = crop_insets_from_display_point(
        projection,
        params,
        handle="left",
        display_x=-500.0,
        display_y=-500.0,
    )
    assert candidate == CropEffectParams(top=Fraction(1, 4))
    candidate = crop_insets_from_display_point(
        projection,
        params,
        handle="top_left",
        display_x=-500.0,
        display_y=2_500.0,
    )
    # The corner handle clamps each axis independently and keeps a visible
    # region by refusing the impossible bottom inset.
    assert candidate == CROP_DRAG_INVALID


def test_crop_mode_uses_one_entry_window_not_the_intersection() -> None:
    first = ClipEffect(
        "crop-a", ClipEffectKind.CROP, CropEffectParams(left=Fraction(1, 4))
    )
    second = ClipEffect(
        "crop-b", ClipEffectKind.CROP, CropEffectParams(right=Fraction(1, 2))
    )
    projection = replace(
        _projection(ClipTransform()), effects=(first, second)
    )
    assert effect_crop_window(projection.effects, local_time=Time.zero()) == (
        Fraction(1, 4),
        Fraction(0),
        Fraction(1, 2),
        Fraction(1),
    )
    assert crop_entry_window(first.params) == (
        Fraction(1, 4),
        Fraction(0),
        Fraction(1),
        Fraction(1),
    )


def test_crop_participation_uses_the_half_open_active_range() -> None:
    from movix.core import TimeRange

    active_range = TimeRange(
        Time.seconds(1), Time.seconds(2) - Time.seconds(1)
    )
    entry = ClipEffect(
        "crop-range",
        ClipEffectKind.CROP,
        CropEffectParams(left=Fraction(1, 4)),
        active_range=active_range,
    )
    effects = (entry,)
    # Start is inside [start, end); the end instant itself is outside.
    assert effect_crop_window(
        effects, local_time=Time.seconds(1)
    ) == (Fraction(1, 4), Fraction(0), Fraction(1), Fraction(1))
    assert effect_crop_window(
        effects, local_time=Time.seconds(2)
    ) == (Fraction(0), Fraction(0), Fraction(1), Fraction(1))
    # A persistently disabled entry never participates either.
    disabled = ClipEffect(
        "crop-disabled",
        ClipEffectKind.CROP,
        CropEffectParams(left=Fraction(1, 4)),
        enabled=False,
    )
    assert effect_crop_window(
        (disabled,), local_time=Time.seconds(1)
    ) == (Fraction(0), Fraction(0), Fraction(1), Fraction(1))


def _canvas_object(
    clip_id: str,
    transform: ClipTransform,
    *,
    sequence_revision: int = 3,
    local_time: Time | None = None,
    animation: tuple = (),
) -> object:
    from movix.ui._compositing_editor import CanvasObject

    projection = replace(
        _projection(transform),
        clip_id=clip_id,
        project_revision=sequence_revision,
    )
    return CanvasObject(
        projection=projection,
        local_time=local_time or Time.zero(),
        static_transform=transform,
        animation=animation,
    )


def _selection(
    objects: tuple,
    *,
    selected: tuple[str, ...],
    primary: str | None = None,
    inactive: tuple[str, ...] = (),
) -> object:
    from movix.ui._compositing_editor import CanvasSelectionProjection

    return CanvasSelectionProjection(
        sequence_id="sequence-1",
        project_revision=3,
        canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        objects=objects,
        selected_clip_ids=selected,
        primary_clip_id=primary,
        inactive_selected_clip_ids=inactive,
    )


def test_canvas_hit_test_prefers_the_topmost_overlapping_object() -> None:
    from movix.ui._compositing_editor import canvas_hit_test

    lower = _canvas_object("clip-lower", ClipTransform())
    upper = _canvas_object(
        "clip-upper",
        ClipTransform(scale=Fraction(1, 2)),
    )
    selection = _selection(
        (lower, upper), selected=("clip-lower",), primary="clip-lower"
    )

    hit = canvas_hit_test(selection, 960.0, 540.0)
    assert hit is not None and hit.clip_id == "clip-upper"
    edge = canvas_hit_test(selection, 10.0, 10.0)
    assert edge is not None and edge.clip_id == "clip-lower"


def test_canvas_hit_test_respects_rotation() -> None:
    from movix.ui._compositing_editor import canvas_hit_test

    rotated = _canvas_object(
        "clip-rotated",
        ClipTransform(scale=Fraction(1, 4), rotation_degrees_cw=Fraction(45)),
    )
    selection = _selection(
        (rotated,), selected=("clip-rotated",), primary="clip-rotated"
    )

    # The rotated quarter-scale rectangle no longer covers this corner.
    assert canvas_hit_test(selection, 480.0, 270.0) is None
    assert canvas_hit_test(selection, 960.0, 540.0) is not None


def test_canvas_object_bounds_follow_scale_position_and_crop() -> None:
    from movix.ui._compositing_editor import canvas_object_bounds

    centered = ClipTransform(scale=Fraction(1, 2))
    bounds = canvas_object_bounds(_canvas_object("clip-1", centered))
    assert bounds == (480.0, 270.0, 1440.0, 810.0)

    offset = replace(centered, position_x=Fraction(100))
    bounds = canvas_object_bounds(_canvas_object("clip-1", offset))
    assert bounds == (580.0, 270.0, 1540.0, 810.0)

    crop = ClipEffect(
        "crop-1",
        ClipEffectKind.CROP,
        CropEffectParams(left=Fraction(1, 2)),
    )
    projection = replace(
        _projection(centered), effects=(crop,)
    )
    from movix.ui._compositing_editor import CanvasObject

    cropped = CanvasObject(
        projection=projection,
        local_time=Time.zero(),
        static_transform=centered,
    )
    assert canvas_object_bounds(cropped) == (960.0, 270.0, 1440.0, 810.0)


def test_canvas_marquee_selects_intersecting_objects() -> None:
    from movix.ui._compositing_editor import canvas_marquee_selection

    left = _canvas_object(
        "clip-left", ClipTransform(position_x=Fraction(-600))
    )
    right = _canvas_object(
        "clip-right", ClipTransform(position_x=Fraction(600))
    )
    selection = _selection((left, right), selected=())

    # A sweep entirely inside the left object's visible box touches only it.
    assert canvas_marquee_selection(
        selection, left=300.0, top=300.0, right=400.0, bottom=400.0
    ) == ("clip-left",)
    # A full-canvas sweep touches both.
    assert canvas_marquee_selection(
        selection, left=0.0, top=0.0, right=1920.0, bottom=1080.0
    ) == ("clip-left", "clip-right")
    # A corner drag is normalized to a positive box.
    assert canvas_marquee_selection(
        selection, left=400.0, top=400.0, right=300.0, bottom=300.0
    ) == ("clip-left",)


def test_canvas_selection_rejects_inactive_identity_that_is_still_drawn() -> None:
    from movix.ui._compositing_editor import CanvasSelectionProjection

    drawn = _canvas_object("clip-1", ClipTransform())
    with pytest.raises(ValueError):
        CanvasSelectionProjection(
            sequence_id="sequence-1",
            project_revision=3,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
            objects=(drawn,),
            selected_clip_ids=("clip-1",),
            primary_clip_id="clip-1",
            inactive_selected_clip_ids=("clip-1",),
        )


def test_canvas_selection_requires_a_primary_member() -> None:
    from movix.ui._compositing_editor import CanvasSelectionProjection

    with pytest.raises(ValueError):
        CanvasSelectionProjection(
            sequence_id="sequence-1",
            project_revision=3,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
            objects=(),
            selected_clip_ids=("clip-1",),
            primary_clip_id="clip-2",
        )


def test_mirror_swaps_composition_corners_in_place() -> None:
    plain = composition_corners(_projection(ClipTransform()))
    mirrored = composition_corners(
        _projection(ClipTransform(mirror_horizontal=True))
    )

    # Same rectangle, no geometry change: only the corner labels swap sides.
    assert mirrored[0] == pytest.approx(plain[1])
    assert mirrored[1] == pytest.approx(plain[0])
    assert mirrored[2] == pytest.approx(plain[3])
    assert mirrored[3] == pytest.approx(plain[2])


def test_mirror_flips_the_visible_crop_window_to_the_other_side() -> None:
    params = CropEffectParams(left=Fraction(1, 4))
    plain = crop_window_display_points(
        _projection(ClipTransform()), params
    )
    mirrored = crop_window_display_points(
        _projection(ClipTransform(mirror_horizontal=True)), params
    )

    plain_xs = sorted({round(point[0], 6) for point in plain})
    mirrored_xs = sorted({round(point[0], 6) for point in mirrored})
    # Crop removes the source display left quarter; the mirror then shows the
    # remaining picture on the visual left, so the visible window moves.
    assert plain_xs == pytest.approx([480.0, 1920.0])
    assert mirrored_xs == pytest.approx([0.0, 1440.0])
    # The visible box keeps the same width: mirror is not a scale.
    assert (mirrored_xs[-1] - mirrored_xs[0]) == pytest.approx(
        plain_xs[-1] - plain_xs[0]
    )


def test_mirror_hit_testing_follows_the_flipped_visible_window() -> None:
    projection = _projection(ClipTransform(mirror_horizontal=True))
    params = CropEffectParams(left=Fraction(1, 2))
    quad = crop_window_display_points(projection, params)

    # The cropped-away source left half is displayed on the right side, so the
    # left half of the canvas is the visible, hittable picture.
    assert display_point_in_quad(200.0, 540.0, quad)
    assert not display_point_in_quad(1700.0, 540.0, quad)


def test_crop_handle_round_trip_survives_mirror() -> None:
    transform = ClipTransform(
        position_x=Fraction(21, 2),
        position_y=Fraction(-9),
        scale=Fraction(4, 3),
        rotation_degrees_cw=Fraction(23),
        mirror_horizontal=True,
    )
    projection = _projection(
        transform,
        source_width=Fraction(160) * Fraction(3, 2),
        source_height=Fraction(96),
    )
    params = CropEffectParams(
        left=Fraction(1, 10),
        top=Fraction(1, 8),
        right=Fraction(1, 20),
        bottom=Fraction(3, 20),
    )
    expected = crop_entry_window(params)
    for name, display_x, display_y in crop_handle_display_points(
        projection, params
    ):
        normalized_x, normalized_y = display_point_to_source_normalized(
            projection, display_x, display_y
        )
        if name in ("left", "bottom_left", "top_left"):
            assert normalized_x == pytest.approx(float(expected[0]))
        if name in ("right", "top_right", "bottom_right"):
            assert normalized_x == pytest.approx(float(expected[2]))
        if name in ("top", "top_left", "top_right"):
            assert normalized_y == pytest.approx(float(expected[1]))
        if name in ("bottom", "bottom_left", "bottom_right"):
            assert normalized_y == pytest.approx(float(expected[3]))
        candidate = crop_insets_from_display_point(
            projection,
            params,
            handle=name,
            display_x=display_x,
            display_y=display_y,
        )
        assert candidate == params


def test_mirrored_crop_drag_edits_the_same_source_inset() -> None:
    projection = _projection(ClipTransform(mirror_horizontal=True))
    params = CropEffectParams()

    # The source display left edge is drawn on the right of a mirrored object,
    # so the visual-left handle is the source right inset. Dragging it to
    # display x = 480 sets right = 1/4 and leaves the other insets alone.
    by_name = {
        name: (x, y)
        for name, x, y in crop_handle_display_points(projection, params)
    }
    left_display = by_name["right"]
    assert left_display[0] == pytest.approx(0.0)
    candidate = crop_insets_from_display_point(
        projection,
        params,
        handle="right",
        display_x=480.0,
        display_y=540.0,
    )

    assert isinstance(candidate, CropEffectParams)
    assert candidate.right == Fraction(1, 4)
    assert candidate.left == 0
    assert candidate.top == 0
    assert candidate.bottom == 0
