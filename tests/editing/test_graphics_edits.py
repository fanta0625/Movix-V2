"""Title / Graphics editing transactions: history, locks, structure and Fade."""

from __future__ import annotations

from fractions import Fraction
from itertools import count

from movix.core import (
    FrameRate,
    GraphicObject,
    GraphicsColor,
    GraphicsFade,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextBlock,
    GraphicsTextStyle,
    GraphicsTrack,
    LowerThirdObject,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TitleObject,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.editing import (
    AddGraphicsTrackEdit,
    DuplicateGraphicsObjectEdit,
    InsertGraphicsObjectsEdit,
    MoveGraphicsObjectEdit,
    RemoveGraphicsObjectsEdit,
    SetGraphicsFadeEdit,
    SetGraphicsObjectEdit,
    SetTrackLockEdit,
    SplitGraphicsObjectEdit,
    TrimGraphicsObjectEndEdit,
    TrimGraphicsObjectStartEdit,
)
from movix.editing._project_history import ProjectEditStatus
from movix.editing._snapshots import thaw_json

from tests.editing.composite_support import execute, fresh_state, redo, undo

_rate = FrameRate(25)
_ids = count(1)


def _ids_pair() -> tuple[str, str]:
    value = next(_ids)
    return f"entry-{value}", f"prepare-{value}"


def _time(frames: int) -> Time:
    return Time.frames(frames, _rate)


def _style() -> GraphicsTextStyle:
    return GraphicsTextStyle.default(font_family="Segoe UI")


def _title(
    object_id: str = "title-1",
    *,
    start: int = 0,
    duration: int = 50,
    text: str = "你好 Movix",
) -> TitleObject:
    return TitleObject(
        object_id,
        TimeRange(_time(start), _time(duration)),
        GraphicsFade(),
        GraphicsTextBlock(text, _style()),
        GraphicsShapeStyle(
            GraphicsShape.RECTANGLE,
            Fraction(1, 10),
            Fraction(1, 10),
            Fraction(1, 2),
            Fraction(1, 5),
            GraphicsColor(0, 0, 0, 180),
        ),
    )


def _lower_third(object_id: str = "lower-1") -> LowerThirdObject:
    return LowerThirdObject(
        object_id,
        TimeRange(_time(60), _time(40)),
        GraphicsFade(_time(5), _time(5)),
        GraphicsTextBlock("张三", _style()),
        GraphicsTextBlock("导演", _style()),
    )


def _project() -> Project:
    project = Project.create(
        name="Graphics",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _rate, ProgramCanvas(1280, 720, Fraction(1))
        ),
        project_id="project-graphics-edit",
        sequence_id="sequence-graphics-edit",
        timeline_id="timeline-graphics-edit",
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-graphics",
        name="Titles",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((_title(), _lower_third())),
    )
    return project


def _run(state, operation):
    entry_id, prepare_id = _ids_pair()
    return execute(state, operation, entry_id=entry_id, prepare_id=prepare_id)


def _reason(result) -> str:
    details = thaw_json(result.error.details)
    assert isinstance(details, dict)
    return str(details.get("reason"))


def _committed(result, state) -> None:
    assert not hasattr(result, "status") or (
        result.status is not ProjectEditStatus.REJECTED
    ), getattr(result, "error", None)
    assert isinstance(result, type(state))


def _track(state) -> GraphicsTrack:
    graphics = state.project.timeline.get_track("track-graphics").graphics
    assert graphics is not None
    return graphics


def test_add_graphics_track_is_one_reversible_transaction() -> None:
    state = fresh_state(_project(), session_id="session")
    before = create_project_semantic_snapshot(state.project)
    result = _run(
        state,
        AddGraphicsTrackEdit(
            track_id="track-graphics-2",
            name="Overlay",
            objects=(
                GraphicObject(
                    "graphic-1",
                    TimeRange(_time(0), _time(25)),
                    GraphicsFade(),
                    GraphicsShapeStyle.solid(GraphicsColor(0, 0, 0, 255)),
                ),
            ),
        ),
    )
    _committed(result, state)
    assert len(result.history.entries) == 1
    assert tuple(
        track.id for track in result.project.timeline.graphics_tracks
    ) == ("track-graphics", "track-graphics-2")
    assert result.revision == state.revision + 1

    _, prepare_id = _ids_pair()
    undone = undo(result, prepare_id=prepare_id)
    assert isinstance(undone, type(state))
    assert create_project_semantic_snapshot(undone.project).sha256 == (
        before.sha256
    )


def test_text_style_and_background_update_is_one_transaction() -> None:
    state = fresh_state(_project(), session_id="session")
    title = _track(state).object("title-1")
    updated = TitleObject(
        "title-1",
        title.timeline_range,
        title.fade,
        GraphicsTextBlock("新标题", title.text.style),
        None,
    )
    result = _run(state, SetGraphicsObjectEdit("track-graphics", updated))
    _committed(result, state)
    assert _track(result).object("title-1").text.text == "新标题"
    assert _track(result).object("title-1").background is None
    assert _track(result).object("lower-1").secondary.text == "导演"


def test_move_keeps_duration_content_and_fade() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state, MoveGraphicsObjectEdit("track-graphics", "title-1", _time(200))
    )
    _committed(result, state)
    moved = _track(result).object("title-1")
    assert moved.timeline_range.start == _time(200)
    assert moved.timeline_range.duration == _time(50)
    assert moved.fade == GraphicsFade()


def test_move_into_another_object_is_rejected_without_side_effects() -> None:
    state = fresh_state(_project(), session_id="session")
    before = create_project_semantic_snapshot(state.project)
    result = _run(
        state, MoveGraphicsObjectEdit("track-graphics", "title-1", _time(70))
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _reason(result) == "graphics_overlap"
    assert create_project_semantic_snapshot(state.project).sha256 == (
        before.sha256
    )


def test_trim_start_and_end_preserve_style_and_fade() -> None:
    state = fresh_state(_project(), session_id="session")
    trimmed = _run(
        state, TrimGraphicsObjectStartEdit("track-graphics", "title-1", _time(10))
    )
    _committed(trimmed, state)
    assert _track(trimmed).object("title-1").timeline_range == TimeRange(
        _time(10), _time(40)
    )
    end_trimmed = _run(
        trimmed,
        TrimGraphicsObjectEndEdit("track-graphics", "lower-1", _time(80)),
    )
    _committed(end_trimmed, trimmed)
    lower = _track(end_trimmed).object("lower-1")
    assert lower.timeline_range == TimeRange(_time(60), _time(20))
    assert lower.fade == GraphicsFade(_time(5), _time(5))


def test_trim_that_cannot_hold_the_fade_is_rejected() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        TrimGraphicsObjectEndEdit("track-graphics", "lower-1", _time(68)),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert (
        _reason(result) == "graphics_fade_exceeds_duration"
    )
    assert _track(state).object("lower-1").timeline_range.end == _time(100)


def test_set_and_clear_fade_is_reversible() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        SetGraphicsFadeEdit(
            "track-graphics", "title-1", GraphicsFade(_time(4), _time(4))
        ),
    )
    _committed(result, state)
    assert _track(result).object("title-1").fade == GraphicsFade(
        _time(4), _time(4)
    )
    cleared = _run(
        state,
        SetGraphicsFadeEdit("track-graphics", "lower-1", GraphicsFade()),
    )
    _committed(cleared, state)
    assert _track(cleared).object("lower-1").fade.is_cleared


def test_fade_larger_than_the_object_is_rejected() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        SetGraphicsFadeEdit(
            "track-graphics", "title-1", GraphicsFade(_time(30), _time(30))
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert (
        _reason(result) == "graphics_fade_exceeds_duration"
    )


def test_split_assigns_new_identity_and_preserves_visible_content() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        SplitGraphicsObjectEdit(
            "track-graphics", "title-1", _time(20), "title-1-right"
        ),
    )
    _committed(result, state)
    left = _track(result).object("title-1")
    right = _track(result).object("title-1-right")
    assert left.timeline_range == TimeRange(_time(0), _time(20))
    assert right.timeline_range == TimeRange(_time(20), _time(30))
    assert left.text == right.text
    assert left.background == right.background


def test_split_inside_a_fade_window_is_rejected() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        SplitGraphicsObjectEdit(
            "track-graphics", "lower-1", _time(62), "lower-1-right"
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _reason(result) == "graphics_split_inside_fade"


def test_split_keeps_the_rear_fade_and_drops_the_front_one() -> None:
    state = fresh_state(_project(), session_id="session")
    faded = _run(
        state,
        SetGraphicsFadeEdit(
            "track-graphics", "title-1", GraphicsFade(_time(5), _time(5))
        ),
    )
    _committed(faded, state)
    state = faded
    trimmed = _run(
        state,
        TrimGraphicsObjectStartEdit("track-graphics", "lower-1", _time(70)),
    )
    _committed(trimmed, state)
    result = _run(
        trimmed,
        SplitGraphicsObjectEdit(
            "track-graphics", "lower-1", _time(90), "lower-1-right"
        ),
    )
    _committed(result, state)
    left = _track(result).object("lower-1")
    right = _track(result).object("lower-1-right")
    assert left.fade == GraphicsFade(_time(5), Time.zero())
    assert right.fade == GraphicsFade(Time.zero(), _time(5))


def test_duplicate_gets_a_new_identity_and_copies_everything() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        DuplicateGraphicsObjectEdit(
            "track-graphics", "lower-1", "lower-1-copy", _time(200)
        ),
    )
    _committed(result, state)
    source = _track(result).object("lower-1")
    copy = _track(result).object("lower-1-copy")
    assert copy.id != source.id
    assert copy.timeline_range == TimeRange(_time(200), _time(40))
    assert copy.fade == source.fade
    assert copy.primary == source.primary
    assert copy.secondary == source.secondary


def test_insert_and_remove_objects() -> None:
    state = fresh_state(_project(), session_id="session")
    inserted = _run(
        state,
        InsertGraphicsObjectsEdit(
            "track-graphics",
            (
                GraphicObject(
                    "graphic-1",
                    TimeRange(_time(150), _time(25)),
                    GraphicsFade(),
                    GraphicsShapeStyle(
                        GraphicsShape.ELLIPSE,
                        Fraction(1, 4),
                        Fraction(1, 4),
                        Fraction(1, 2),
                        Fraction(1, 2),
                        GraphicsColor(10, 20, 30, 255),
                    ),
                ),
            ),
        ),
    )
    _committed(inserted, state)
    assert tuple(item.id for item in _track(inserted).objects) == (
        "title-1",
        "lower-1",
        "graphic-1",
    )
    removed = _run(
        inserted, RemoveGraphicsObjectsEdit("track-graphics", ("graphic-1",))
    )
    _committed(removed, inserted)
    assert tuple(item.id for item in _track(removed).objects) == (
        "title-1",
        "lower-1",
    )


def test_locked_track_rejects_every_graphics_edit() -> None:
    state = fresh_state(_project(), session_id="session")
    locked = _run(state, SetTrackLockEdit("track-graphics", True))
    _committed(locked, state)
    state = locked
    before = create_project_semantic_snapshot(state.project)
    for operation in (
        MoveGraphicsObjectEdit("track-graphics", "title-1", _time(200)),
        SetGraphicsFadeEdit(
            "track-graphics", "title-1", GraphicsFade(_time(2), _time(2))
        ),
        RemoveGraphicsObjectsEdit("track-graphics", ("lower-1",)),
    ):
        result = _run(state, operation)
        assert result.status is ProjectEditStatus.REJECTED
        assert _reason(result) == "track_locked"
    assert create_project_semantic_snapshot(state.project).sha256 == (
        before.sha256
    )


def test_undo_redo_replays_graphics_transactions_exactly() -> None:
    state = fresh_state(_project(), session_id="session")
    after = _run(
        state, MoveGraphicsObjectEdit("track-graphics", "title-1", _time(200))
    )
    _committed(after, state)
    snapshot = create_project_semantic_snapshot(after.project)
    _, prepare_id = _ids_pair()
    undone = undo(after, prepare_id=prepare_id)
    assert isinstance(undone, type(state))
    assert _track(undone).object("title-1").timeline_range.start == Time(0, 1)
    _, prepare_id = _ids_pair()
    redone = redo(undone, prepare_id=prepare_id)
    assert isinstance(redone, type(state))
    assert create_project_semantic_snapshot(redone.project).sha256 == (
        snapshot.sha256
    )


def test_unknown_object_is_a_typed_rejection() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state, MoveGraphicsObjectEdit("track-graphics", "missing", _time(0))
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _reason(result) == "entity_not_found"


# -- per-character text animation ---------------------------------------


def _animation(frames: int = 10):
    from movix.core import (
        GraphicsTextAnimation,
        GraphicsTextAnimationEasing,
        GraphicsTextAnimationPreset,
    )

    return GraphicsTextAnimation(
        GraphicsTextAnimationPreset.FADE,
        _time(frames),
        GraphicsTextAnimationEasing.EASE_IN_OUT,
    )


def test_set_and_clear_text_animation_is_one_reversible_transaction() -> None:
    from movix.core import GraphicsTextAnimation
    from movix.editing import SetGraphicsTextAnimationEdit

    state = fresh_state(_project(), session_id="session")
    before = create_project_semantic_snapshot(state.project)
    result = _run(
        state,
        SetGraphicsTextAnimationEdit(
            "track-graphics", "title-1", _animation(10)
        ),
    )
    _committed(result, state)
    assert len(result.history.entries) == 1
    assert result.revision == state.revision + 1
    committed = _track(result).object("title-1")
    assert isinstance(committed.text_animation, GraphicsTextAnimation)
    assert committed.text_animation.duration == _time(10)
    assert committed.text.text == "你好 Movix"

    cleared = _run(
        result,
        SetGraphicsTextAnimationEdit("track-graphics", "title-1", None),
    )
    _committed(cleared, result)
    assert _track(cleared).object("title-1").text_animation is None

    _, prepare_id = _ids_pair()
    undone = undo(cleared, prepare_id=prepare_id)
    assert _track(undone).object("title-1").text_animation is not None
    _, prepare_id = _ids_pair()
    undone = undo(undone, prepare_id=prepare_id)
    assert create_project_semantic_snapshot(undone.project).sha256 == (
        before.sha256
    )


def test_text_animation_longer_than_the_object_is_rejected() -> None:
    from movix.editing import SetGraphicsTextAnimationEdit

    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        SetGraphicsTextAnimationEdit(
            "track-graphics", "title-1", _animation(60)
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _reason(result) == "graphics_text_animation_exceeds_duration"
    assert _track(state).object("title-1").text_animation is None


def test_graphic_objects_cannot_own_a_text_animation() -> None:
    from movix.core import GraphicsTextAnimation
    from movix.editing import SetGraphicsTextAnimationEdit

    state = fresh_state(_project(), session_id="session")
    graphic_added = _run(
        state,
        InsertGraphicsObjectsEdit(
            "track-graphics",
            (
                GraphicObject(
                    "graphic-anim",
                    TimeRange(_time(200), _time(25)),
                    GraphicsFade(),
                    GraphicsShapeStyle.solid(GraphicsColor(0, 0, 0, 255)),
                ),
            ),
        ),
    )
    _committed(graphic_added, state)
    result = _run(
        graphic_added,
        SetGraphicsTextAnimationEdit(
            "track-graphics", "graphic-anim", _animation(5)
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert (
        _reason(result) == "graphics_text_animation_requires_text"
    )


def test_trim_that_cannot_hold_the_text_animation_is_rejected() -> None:
    from movix.editing import SetGraphicsTextAnimationEdit

    state = fresh_state(_project(), session_id="session")
    animated = _run(
        state,
        SetGraphicsTextAnimationEdit(
            "track-graphics", "title-1", _animation(10)
        ),
    )
    _committed(animated, state)
    result = _run(
        animated,
        TrimGraphicsObjectEndEdit("track-graphics", "title-1", _time(9)),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _reason(result) == "graphics_text_animation_exceeds_duration"
    assert _track(state).object("title-1").timeline_range == TimeRange(
        _time(0), _time(50)
    )


def test_split_inside_a_text_animation_window_is_rejected() -> None:
    from movix.editing import SetGraphicsTextAnimationEdit

    state = fresh_state(_project(), session_id="session")
    animated = _run(
        state,
        SetGraphicsTextAnimationEdit(
            "track-graphics", "title-1", _animation(10)
        ),
    )
    _committed(animated, state)
    result = _run(
        animated,
        SplitGraphicsObjectEdit(
            "track-graphics", "title-1", _time(5), "title-1-right"
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _reason(result) == "graphics_split_inside_text_animation"


def test_split_after_the_reveal_keeps_it_on_the_left_half_only() -> None:
    from movix.editing import SetGraphicsTextAnimationEdit

    state = fresh_state(_project(), session_id="session")
    animated = _run(
        state,
        SetGraphicsTextAnimationEdit(
            "track-graphics", "title-1", _animation(10)
        ),
    )
    _committed(animated, state)
    result = _run(
        animated,
        SplitGraphicsObjectEdit(
            "track-graphics", "title-1", _time(10), "title-1-right"
        ),
    )
    _committed(result, state)
    left = _track(result).object("title-1")
    right = _track(result).object("title-1-right")
    assert left.text_animation is not None
    assert right.text_animation is None
    assert left.text.text == right.text.text


def test_duplicate_copies_the_text_animation() -> None:
    from movix.editing import SetGraphicsTextAnimationEdit

    state = fresh_state(_project(), session_id="session")
    animated = _run(
        state,
        SetGraphicsTextAnimationEdit(
            "track-graphics", "title-1", _animation(10)
        ),
    )
    _committed(animated, state)
    result = _run(
        animated,
        DuplicateGraphicsObjectEdit(
            "track-graphics", "title-1", "title-1-copy", _time(200)
        ),
    )
    _committed(result, state)
    copy = _track(result).object("title-1-copy")
    assert copy.text_animation == _track(result).object(
        "title-1"
    ).text_animation


def test_split_of_a_graphic_object_still_works() -> None:
    state = fresh_state(_project(), session_id="session")
    added = _run(
        state,
        InsertGraphicsObjectsEdit(
            "track-graphics",
            (
                GraphicObject(
                    "graphic-split",
                    TimeRange(_time(200), _time(20)),
                    GraphicsFade(),
                    GraphicsShapeStyle.solid(GraphicsColor(0, 0, 0, 255)),
                ),
            ),
        ),
    )
    _committed(added, state)
    result = _run(
        added,
        SplitGraphicsObjectEdit(
            "track-graphics", "graphic-split", _time(210), "graphic-split-r"
        ),
    )
    _committed(result, state)
    assert _track(result).object("graphic-split").timeline_range.duration == (
        _time(10)
    )
    assert _track(result).object("graphic-split-r").timeline_range.duration == (
        _time(10)
    )
