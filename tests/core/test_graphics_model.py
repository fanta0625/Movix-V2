"""Title / Lower Third / Graphic Core model, codec and Fade policy."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    CoreError,
    ErrorCode,
    FrameRate,
    GraphicObject,
    GraphicsColor,
    GraphicsFade,
    GraphicsFont,
    GraphicsKind,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextBlock,
    GraphicsTextStyle,
    GraphicsTrack,
    LowerThirdObject,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    Time,
    TimeRange,
    TitleObject,
    TrackKind,
    create_project_semantic_snapshot,
    graphics_fade_alpha,
    validate_graphics_objects_against_program,
)
from movix.core._project_codec import project_from_dict, project_to_dict

_rate = FrameRate(25)
_CONTEXT = ProjectDocumentContext(MediaPathFlavor.POSIX, "/graphics.movix")


def _time(frames: int) -> Time:
    return Time.frames(frames, _rate)


def _range(start: int, duration: int) -> TimeRange:
    return TimeRange(_time(start), _time(duration))


def _style(
    *,
    family: str = "Segoe UI",
    x: Fraction = Fraction(1, 2),
    y: Fraction = Fraction(1, 2),
) -> GraphicsTextStyle:
    return GraphicsTextStyle.default(font_family=family, x_fraction=x, y_fraction=y)


def _block(text: str = "你好 Movix", *, family: str = "Segoe UI") -> GraphicsTextBlock:
    return GraphicsTextBlock(text, _style(family=family))


def _background() -> GraphicsShapeStyle:
    return GraphicsShapeStyle(
        GraphicsShape.RECTANGLE,
        Fraction(1, 10),
        Fraction(1, 10),
        Fraction(1, 2),
        Fraction(1, 5),
        GraphicsColor(0, 0, 0, 180),
    )


def _title(object_id: str = "title-1", start: int = 0, duration: int = 50) -> TitleObject:
    return TitleObject(
        object_id,
        _range(start, duration),
        GraphicsFade(),
        _block(),
        _background(),
    )


def _lower_third(object_id: str = "lower-1", start: int = 60) -> LowerThirdObject:
    return LowerThirdObject(
        object_id,
        _range(start, 40),
        GraphicsFade(_time(5), _time(5)),
        _block("张三"),
        _block("导演"),
        _background(),
    )


def _graphic(object_id: str = "graphic-1", start: int = 120) -> GraphicObject:
    return GraphicObject(
        object_id,
        _range(start, 25),
        GraphicsFade(),
        GraphicsShapeStyle.solid(GraphicsColor(10, 20, 30, 255), Fraction(1, 2)),
    )


def _project() -> Project:
    project = Project.create(
        name="Graphics",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _rate, ProgramCanvas(1280, 720, Fraction(1))
        ),
        project_id="project-graphics",
        sequence_id="sequence-graphics",
        timeline_id="timeline-graphics",
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-graphics",
        name="Titles",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((_title(), _lower_third(), _graphic())),
    )
    return project


def test_track_kind_token_is_closed() -> None:
    assert TrackKind.GRAPHICS.value == "graphics"
    assert GraphicsKind.LOWER_THIRD.value == "lower_third"


def test_title_requires_visible_text_and_optional_background() -> None:
    with pytest.raises(CoreError) as error:
        GraphicsTextBlock("   ", _style())
    assert error.value.code is ErrorCode.INVALID_GRAPHICS
    assert error.value.details["reason"] == "graphics_text_empty"

    title = TitleObject("t", _range(0, 10), GraphicsFade(), _block(), None)
    assert title.background is None
    assert title.text_blocks == (("title", title.text),)


def test_lower_third_secondary_line_is_optional_and_primary_required() -> None:
    single = LowerThirdObject(
        "l",
        _range(0, 10),
        GraphicsFade(),
        _block("Name"),
        None,
        _background(),
    )
    assert single.secondary is None
    assert tuple(tag for tag, _ in single.text_blocks) == ("primary",)

    with pytest.raises(CoreError):
        LowerThirdObject(
            "l2",
            _range(0, 10),
            GraphicsFade(),
            GraphicsTextBlock("", _style()),
            None,
        )


def test_solid_graphic_must_cover_the_canvas() -> None:
    for kind in (GraphicsShape.RECTANGLE, GraphicsShape.ELLIPSE):
        shape = GraphicsShapeStyle(
            kind,
            Fraction(1, 4),
            Fraction(1, 4),
            Fraction(1, 2),
            Fraction(1, 2),
            GraphicsColor(1, 2, 3, 255),
        )
        graphic = GraphicObject("g", _range(0, 10), GraphicsFade(), shape)
        assert graphic.shape.shape is kind

    with pytest.raises(CoreError) as error:
        GraphicsShapeStyle(
            GraphicsShape.SOLID,
            Fraction(1, 4),
            Fraction(0),
            Fraction(1),
            Fraction(1),
            GraphicsColor(1, 2, 3, 255),
        )
    assert error.value.details["reason"] == "invalid_graphics_shape"


def test_invalid_style_values_are_rejected() -> None:
    with pytest.raises(CoreError):
        GraphicsTextStyle.default(font_family="Segoe UI").__class__(
            font=GraphicsFont("Segoe UI"),
            size_fraction=Fraction(0),
            color=GraphicsColor(255, 255, 255),
            alignment=GraphicsTextStyle.default(
                font_family="Segoe UI"
            ).alignment,
            line_spacing=Fraction(1),
            letter_spacing=Fraction(0),
            outline=GraphicsTextStyle.default(
                font_family="Segoe UI"
            ).outline,
            shadow=GraphicsTextStyle.default(font_family="Segoe UI").shadow,
            x_fraction=Fraction(1, 2),
            y_fraction=Fraction(1, 2),
            max_width_fraction=Fraction(1),
        )


def test_fade_must_fit_the_object_duration() -> None:
    with pytest.raises(CoreError) as error:
        TitleObject(
            "t",
            _range(0, 10),
            GraphicsFade(_time(6), _time(6)),
            _block(),
        )
    assert error.value.details["reason"] == "graphics_fade_exceeds_duration"

    title = TitleObject(
        "t", _range(0, 10), GraphicsFade(_time(5), _time(5)), _block()
    )
    assert title.fade.total == _time(10)


def test_fade_alpha_is_the_single_per_frame_policy() -> None:
    fade = GraphicsFade(_time(10), _time(4))
    bounds = _range(0, 40)
    assert graphics_fade_alpha(bounds, fade, _time(-1)) == Fraction(0)
    assert graphics_fade_alpha(bounds, fade, _time(0)) == Fraction(0)
    assert graphics_fade_alpha(bounds, fade, _time(5)) == Fraction(1, 2)
    assert graphics_fade_alpha(bounds, fade, _time(10)) == Fraction(1)
    assert graphics_fade_alpha(bounds, fade, _time(38)) == Fraction(1, 2)
    assert graphics_fade_alpha(bounds, fade, _time(39)) == Fraction(1, 4)


def test_objects_in_one_track_must_not_overlap() -> None:
    with pytest.raises(CoreError) as error:
        GraphicsTrack((_title(start=0, duration=50), _graphic(start=40)))
    assert error.value.code is ErrorCode.GRAPHICS_OVERLAP
    assert error.value.details["conflicting_object_id"] == "title-1"


def test_duplicate_object_identity_is_rejected() -> None:
    with pytest.raises(CoreError) as error:
        GraphicsTrack((_title(), _title(start=60)))
    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_objects_are_sorted_and_queried_by_program_time() -> None:
    track = GraphicsTrack((_graphic(start=120), _title(), _lower_third()))
    assert tuple(item.id for item in track.objects) == (
        "title-1",
        "lower-1",
        "graphic-1",
    )
    assert track.objects_at(_time(10))[0].id == "title-1"
    assert track.objects_at(_time(70))[0].id == "lower-1"
    assert track.objects_at(_time(130))[0].id == "graphic-1"
    assert track.objects_at(_time(55)) == ()
    assert track.duration == _time(145)


def test_project_json_round_trip_preserves_every_graphics_field() -> None:
    project = _project()
    document = project_to_dict(project, target_context=_CONTEXT)
    track = document["timeline"]["tracks"][0]
    assert track["kind"] == "graphics"
    assert track["caption"] is None
    assert [item["kind"] for item in track["graphics"]["objects"]] == [
        "title",
        "lower_third",
        "graphic",
    ]
    restored = project_from_dict(document, source_context=_CONTEXT)
    assert restored.timeline.tracks[0].graphics == (
        project.timeline.tracks[0].graphics
    )
    assert create_project_semantic_snapshot(restored).sha256 == (
        create_project_semantic_snapshot(project).sha256
    )


@pytest.mark.parametrize("kind", ("subtitle", "slate", ""))
def test_unknown_object_kind_is_rejected(kind: str) -> None:
    from movix.core._project_document_fields import ProjectFormatError

    document = project_to_dict(_project(), target_context=_CONTEXT)
    objects = document["timeline"]["tracks"][0]["graphics"]["objects"]
    objects[0]["kind"] = kind
    with pytest.raises(ProjectFormatError):
        project_from_dict(document, source_context=_CONTEXT)


def test_mixed_object_document_fields_are_rejected() -> None:
    from movix.core._project_document_fields import ProjectFormatError

    document = project_to_dict(_project(), target_context=_CONTEXT)
    objects = document["timeline"]["tracks"][0]["graphics"]["objects"]
    # A Graphic document must not carry a Title text block.
    graphic = objects[2]
    graphic["text"] = objects[0]["text"]
    with pytest.raises(ProjectFormatError):
        project_from_dict(document, source_context=_CONTEXT)


def test_unknown_graphics_field_is_rejected() -> None:
    from movix.core._project_document_fields import ProjectFormatError

    document = project_to_dict(_project(), target_context=_CONTEXT)
    document["timeline"]["tracks"][0]["graphics"]["objects"][0]["scale"] = "2"
    with pytest.raises(ProjectFormatError):
        project_from_dict(document, source_context=_CONTEXT)


def test_graphics_track_rejects_clips_and_audio_level() -> None:
    from movix.core import Track

    with pytest.raises(CoreError):
        Track("t", "T", TrackKind.GRAPHICS, (), caption=None)
    with pytest.raises(CoreError) as error:
        Track(
            "t",
            "T",
            TrackKind.GRAPHICS,
            (),
            graphics=GraphicsTrack(()),
            audio_level_db=Fraction(1),
        )
    assert error.value.code is ErrorCode.INVALID_TRACK


def test_frame_alignment_of_objects_and_fade_is_validated_against_program() -> None:
    aligned = GraphicsTrack((_lower_third(),))
    validate_graphics_objects_against_program(
        aligned, edit_rate=_rate, track_id="track-1"
    )
    misaligned = GraphicsTrack(
        (
            TitleObject(
                "t",
                TimeRange(
                    Time(1, 50),
                    Time(1, 25),
                ),
                GraphicsFade(),
                _block(),
            ),
        )
    )
    with pytest.raises(CoreError) as error:
        validate_graphics_objects_against_program(
            misaligned, edit_rate=_rate, track_id="track-1"
        )
    assert error.value.code is ErrorCode.FRAME_MISALIGNED


# -- per-character text animation ---------------------------------------


def _animation(
    *,
    preset: "GraphicsTextAnimationPreset" = None,
    frames: int = 10,
    easing: "GraphicsTextAnimationEasing" = None,
) -> "GraphicsTextAnimation":
    from movix.core import (
        GraphicsTextAnimation,
        GraphicsTextAnimationEasing,
        GraphicsTextAnimationPreset,
    )

    return GraphicsTextAnimation(
        preset or GraphicsTextAnimationPreset.FADE,
        _time(frames),
        easing or GraphicsTextAnimationEasing.LINEAR,
    )


def test_text_animation_duration_must_be_positive_and_fit_the_object() -> None:
    from movix.core import (
        GraphicsTextAnimation,
        GraphicsTextAnimationPreset,
    )

    with pytest.raises(CoreError) as error:
        GraphicsTextAnimation(GraphicsTextAnimationPreset.APPEAR, Time.zero())
    assert error.value.details["reason"] == (
        "graphics_text_animation_zero_duration"
    )

    with pytest.raises(CoreError) as error:
        TitleObject(
            "t",
            _range(0, 10),
            GraphicsFade(),
            _block(),
            None,
            _animation(frames=11),
        )
    assert error.value.details["reason"] == (
        "graphics_text_animation_exceeds_duration"
    )


def test_only_text_objects_carry_a_text_animation() -> None:
    title = TitleObject(
        "t", _range(0, 10), GraphicsFade(), _block(), None, _animation(frames=10)
    )
    assert title.text_animation is not None
    clear = title.with_text_animation(None)
    assert clear.text_animation is None
    # Structural helpers preserve the animation.
    assert title.with_timeline_range(_range(2, 20)).text_animation is not None
    assert title.with_fade(GraphicsFade(_time(2), Time.zero())).text_animation
    assert title.with_identity("t2").text_animation is not None

    graphic = _graphic()
    assert getattr(graphic, "text_animation", None) is None


def test_text_animation_is_persisted_and_absent_when_cleared() -> None:
    project = _project()
    timeline = project.timeline
    title = timeline.get_graphics_object("title-1")
    editor = project.edit_timeline(timeline.id)
    editor.replace_graphics(
        "track-graphics",
        GraphicsTrack(
            (
                title.with_text_animation(_animation(frames=10)),
                *_other_objects(timeline),
            )
        ),
    )
    animated = project
    document = project_to_dict(animated, target_context=_CONTEXT)
    objects = document["timeline"]["tracks"][0]["graphics"]["objects"]
    assert objects[0]["text_animation"] == {
        "preset": "fade",
        "duration": {"value": 10, "timescale": 25},
        "easing": "linear",
    }
    restored = project_from_dict(document, source_context=_CONTEXT)
    assert (
        restored.timeline.get_graphics_object("title-1").text_animation
        == title.with_text_animation(_animation(frames=10)).text_animation
    )
    assert create_project_semantic_snapshot(restored).sha256 == (
        create_project_semantic_snapshot(animated).sha256
    )

    cleared = project_to_dict(_project(), target_context=_CONTEXT)
    assert "text_animation" not in (
        cleared["timeline"]["tracks"][0]["graphics"]["objects"][0]
    )


def test_graphic_document_rejects_a_text_animation() -> None:
    from movix.core._project_document_fields import ProjectFormatError

    document = project_to_dict(_project(), target_context=_CONTEXT)
    objects = document["timeline"]["tracks"][0]["graphics"]["objects"]
    objects[2]["text_animation"] = {
        "preset": "appear",
        "duration": {"value": 5, "timescale": 25},
        "easing": "linear",
    }
    with pytest.raises(ProjectFormatError):
        project_from_dict(document, source_context=_CONTEXT)


@pytest.mark.parametrize(
    "field,value",
    (
        ("preset", "slide"),
        ("easing", "bounce"),
        ("duration", {"value": -5, "timescale": 25}),
        ("extra", 1),
    ),
)
def test_invalid_text_animation_document_is_rejected(
    field: str, value: object
) -> None:
    from movix.core._project_document_fields import ProjectFormatError

    document = project_to_dict(_project(), target_context=_CONTEXT)
    objects = document["timeline"]["tracks"][0]["graphics"]["objects"]
    animation = {
        "preset": "fade",
        "duration": {"value": 5, "timescale": 25},
        "easing": "linear",
    }
    animation[field] = value
    objects[0]["text_animation"] = animation
    with pytest.raises(ProjectFormatError):
        project_from_dict(document, source_context=_CONTEXT)


def _other_objects(timeline: object) -> tuple[object, ...]:
    return tuple(
        item
        for item in timeline.tracks[0].graphics.objects
        if item.id != "title-1"
    )


def test_text_animation_frame_alignment_is_validated_against_program() -> None:
    aligned = GraphicsTrack(
        (
            TitleObject(
                "t",
                _range(0, 50),
                GraphicsFade(),
                _block(),
                None,
                _animation(frames=10),
            ),
        )
    )
    validate_graphics_objects_against_program(
        aligned, edit_rate=_rate, track_id="track-1"
    )
    unaligned = GraphicsTrack(
        (
            TitleObject(
                "t",
                _range(0, 50),
                GraphicsFade(),
                _block(),
                None,
                type(_animation(frames=10))(
                    _animation(frames=10).preset, Time(1, 7)
                ),
            ),
        )
    )
    with pytest.raises(CoreError) as error:
        validate_graphics_objects_against_program(
            unaligned, edit_rate=_rate, track_id="track-1"
        )
    assert error.value.code is ErrorCode.FRAME_MISALIGNED
