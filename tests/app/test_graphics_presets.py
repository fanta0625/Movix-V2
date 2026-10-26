"""Built-in Title / Lower Third presets and their explicit application."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    AddGraphicsObjectCommandPayload,
    AddGraphicsTrackCommandPayload,
    CommandId,
    CommandResultStatus,
    GRAPHICS_STYLE_PRESETS,
    GraphicsStylePreset,
    SetGraphicsObjectCommandPayload,
    apply_graphics_style_preset,
    graphics_default_title,
    graphics_style_preset,
)
from movix.core import (
    GRAPHICS_LETTER_SPACING_MAX,
    GRAPHICS_LETTER_SPACING_MIN,
    GRAPHICS_LINE_SPACING_MAX,
    GRAPHICS_LINE_SPACING_MIN,
    GRAPHICS_SIZE_FRACTION_MAX,
    GRAPHICS_SIZE_FRACTION_MIN,
    GRAPHICS_WEIGHTS,
    FrameRate,
    GraphicObject,
    GraphicsColor,
    GraphicsFade,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextAnimation,
    GraphicsTextAnimationPreset,
    GraphicsTextBlock,
    GraphicsTextStyle,
    GraphicsTrack,
    LowerThirdObject,
    Time,
    TimeRange,
    TitleObject,
)
from tests.app.test_clip_blend_mode_commands import _dispatch, _open

_rate = FrameRate(25)


def _style(family: str = "Segoe UI") -> GraphicsTextStyle:
    return GraphicsTextStyle.default(
        font_family=family,
        x_fraction=Fraction(1, 5),
        y_fraction=Fraction(3, 4),
    )


def _title(text: str = "多行标题\n第二行") -> TitleObject:
    return TitleObject(
        "title-preset",
        TimeRange(Time.frames(25, _rate), Time.frames(50, _rate)),
        GraphicsFade(Time.frames(4, _rate), Time.frames(6, _rate)),
        GraphicsTextBlock(text, _style()),
        GraphicsShapeStyle(
            GraphicsShape.RECTANGLE,
            Fraction(1, 10),
            Fraction(1, 10),
            Fraction(1, 2),
            Fraction(1, 5),
            GraphicsColor(0, 0, 0, 200),
        ),
        GraphicsTextAnimation(
            GraphicsTextAnimationPreset.FADE, Time.frames(10, _rate)
        ),
    )


def _lower_third() -> LowerThirdObject:
    return LowerThirdObject(
        "lower-preset",
        TimeRange(Time.frames(0, _rate), Time.frames(50, _rate)),
        GraphicsFade(),
        GraphicsTextBlock("张三", _style()),
        GraphicsTextBlock("导演", _style()),
        None,
    )


def test_preset_ids_and_labels_are_unique_and_valid() -> None:
    ids = [preset.preset_id for preset in GRAPHICS_STYLE_PRESETS]
    labels = [preset.label for preset in GRAPHICS_STYLE_PRESETS]
    assert len(ids) == len(set(ids))
    assert len(labels) == len(set(labels))
    assert ids
    for preset in GRAPHICS_STYLE_PRESETS:
        assert isinstance(preset, GraphicsStylePreset)
        assert preset.weight in GRAPHICS_WEIGHTS
        assert (
            GRAPHICS_SIZE_FRACTION_MIN
            <= preset.size_fraction
            <= GRAPHICS_SIZE_FRACTION_MAX
        )
        assert (
            GRAPHICS_LINE_SPACING_MIN
            <= preset.line_spacing
            <= GRAPHICS_LINE_SPACING_MAX
        )
        assert (
            GRAPHICS_LETTER_SPACING_MIN
            <= preset.letter_spacing
            <= GRAPHICS_LETTER_SPACING_MAX
        )
        # Every preset stays applicable to a real Core style.
        assert preset.style_for(_style()) == preset.style_for(_style())
        assert graphics_style_preset(preset.preset_id) is preset


def test_unknown_preset_id_is_rejected() -> None:
    with pytest.raises(ValueError):
        graphics_style_preset("missing-preset")


def test_application_changes_only_the_declared_style_fields() -> None:
    title = _title()
    preset = graphics_style_preset("yellow_pop")
    applied = apply_graphics_style_preset(title, preset)

    assert isinstance(applied, TitleObject)
    assert applied.id == title.id
    assert applied.timeline_range == title.timeline_range
    assert applied.fade == title.fade
    assert applied.background == title.background
    assert applied.text_animation == title.text_animation
    assert applied.text.text == title.text.text
    style = applied.text.style
    assert style.font.family == title.text.style.font.family
    assert style.font.weight == preset.weight
    assert style.size_fraction == preset.size_fraction
    assert style.color == preset.color
    assert style.alignment == preset.alignment
    assert style.outline == preset.outline
    assert style.shadow == preset.shadow
    # Placement is not a style: it is never moved by a preset.
    assert style.x_fraction == title.text.style.x_fraction
    assert style.y_fraction == title.text.style.y_fraction
    assert style.max_width_fraction == title.text.style.max_width_fraction


def test_lower_third_keeps_its_line_hierarchy() -> None:
    lower = _lower_third()
    preset = graphics_style_preset("bold_shadow")
    applied = apply_graphics_style_preset(lower, preset)
    assert isinstance(applied, LowerThirdObject)
    assert applied.primary.text == "张三"
    assert applied.secondary is not None
    assert applied.secondary.text == "导演"
    assert applied.primary.style.font.weight == preset.weight
    assert applied.secondary.style.font.weight == preset.weight
    assert applied.primary.style.size_fraction == preset.size_fraction
    assert applied.secondary.style.size_fraction == (
        preset.size_fraction * preset.secondary_scale
    )
    assert applied.primary.style.size_fraction > (
        applied.secondary.style.size_fraction
    )


def test_graphic_objects_have_no_style_preset() -> None:
    graphic = GraphicObject(
        "graphic-preset",
        TimeRange(Time.zero(), Time.frames(25, _rate)),
        GraphicsFade(),
        GraphicsShapeStyle.solid(GraphicsColor(0, 0, 0, 255)),
    )
    with pytest.raises(ValueError):
        apply_graphics_style_preset(
            graphic, graphics_style_preset("clean_white")
        )


def test_preset_application_is_one_router_transaction(tmp_path: Path) -> None:
    _, router, session, _, _ = _open(tmp_path)
    track = _dispatch(
        router,
        AddGraphicsTrackCommandPayload("Titles"),
        command_id=CommandId.EDIT_ADD_GRAPHICS_TRACK,
    )
    assert track.status is CommandResultStatus.EXECUTED
    track_id = session.observe().project.timeline.graphics_tracks[0].id

    title = graphics_default_title(font_family="Arial", text="标题 Title")
    created = _dispatch(
        router,
        AddGraphicsObjectCommandPayload(
            track_id,
            title,
            Time.zero(),
            Time.seconds(5),
        ),
        command_id=CommandId.EDIT_ADD_GRAPHICS_OBJECT,
    )
    assert created.status is CommandResultStatus.EXECUTED
    before = session.observe()
    stored = before.project.timeline.get_graphics_object(title.id)
    preset = graphics_style_preset("editorial_light")
    applied = apply_graphics_style_preset(stored, preset)

    result = _dispatch(
        router,
        SetGraphicsObjectCommandPayload(
            track_id,
            origin_id=stored.id,
            object=applied,
        ),
        command_id=CommandId.EDIT_SET_GRAPHICS_OBJECT,
    )
    assert result.status is CommandResultStatus.EXECUTED
    after = session.observe()
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert after.state.project_revision == before.state.project_revision + 1
    updated = after.project.timeline.get_graphics_object(stored.id)
    assert updated.id == stored.id
    assert updated.text.text == stored.text.text
    assert updated.timeline_range == stored.timeline_range
    assert updated.text.style.font.weight == preset.weight
    assert updated.text.style.color == preset.color
    assert updated.text.style.alignment == preset.alignment
    assert updated.text.style.x_fraction == stored.text.style.x_fraction
