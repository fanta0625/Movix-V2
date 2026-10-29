"""Animation resource and sticker editing transactions."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AnimationPlayback,
    AnimationResource,
    AnimationStickerObject,
    CoreError,
    ErrorCode,
    FrameRate,
    GraphicsFade,
    GraphicsTrack,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
)
from movix.editing import (
    AddGraphicsTrackEdit,
    ImportAnimationResourceEdit,
    RemoveAnimationResourceEdit,
    RemoveGraphicsObjectsEdit,
    SetGraphicsObjectEdit,
    SetTrackLockEdit,
)
from movix.editing._project_history import ProjectEditStatus
from tests.core.support import local_media_target
from tests.editing.composite_support import execute, fresh_state, redo, undo

_rate = FrameRate(25)


def _time(frames: int) -> Time:
    return Time.frames(frames, _rate)


def _project() -> Project:
    return Project.create(
        name="Stickers",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _rate, ProgramCanvas(640, 360, Fraction(1))
        ),
        project_id="project-edit-sticker",
        sequence_id="sequence-edit-sticker",
        timeline_id="timeline-edit-sticker",
    )


def _resource() -> AnimationResource:
    return AnimationResource(
        "animation-1",
        "Confetti",
        local_media_target("media/confetti.json"),
        "b" * 64,
        64,
        64,
        60,
        FrameRate(30),
    )


def _sticker(object_id: str = "sticker-1") -> AnimationStickerObject:
    return AnimationStickerObject(
        object_id,
        TimeRange(_time(0), _time(75)),
        GraphicsFade(),
        "animation-1",
        AnimationPlayback(),
        Fraction(1, 10),
        Fraction(1, 10),
        Fraction(1, 4),
        Fraction(1),
    )


def _executed(state, operation, entry: str):
    result = execute(
        state, operation, entry_id=f"entry-{entry}", prepare_id=f"prepare-{entry}"
    )
    assert not hasattr(result, "status") or not isinstance(result, str)
    if hasattr(result, "status"):
        assert result.status is not ProjectEditStatus.REJECTED, result
    return result


def test_import_and_remove_resource_are_one_transaction_each() -> None:
    state = fresh_state(_project(), session_id="session")
    state = _executed(state, ImportAnimationResourceEdit(_resource()), "1")
    assert state.project.animation_resources[0].id == "animation-1"
    state = execute(
        state,
        RemoveAnimationResourceEdit("animation-1"),
        entry_id="entry-2",
        prepare_id="prepare-2",
    )
    assert state.project.animation_resources == ()
    undone = undo(state, prepare_id="undo")
    assert undone.project.animation_resources[0].id == "animation-1"
    redone = redo(undone, prepare_id="redo")
    assert redone.project.animation_resources == ()


def test_sticker_rejects_unknown_resource_at_construction() -> None:
    try:
        _project().edit_timeline("timeline-edit-sticker").add_track(
            track_id="track-stickers",
            name="Stickers",
            kind=TrackKind.GRAPHICS,
            graphics=GraphicsTrack((_sticker(),)),
        )
    except CoreError as error:
        assert error.code is ErrorCode.ENTITY_NOT_FOUND
    else:  # pragma: no cover - the reference must be rejected
        raise AssertionError("unknown animation resource was accepted")


def test_sticker_object_edit_is_one_transaction_and_locked_rejects() -> None:
    project = _project()
    project.add_animation_resource(_resource())
    state = fresh_state(project, session_id="session")
    state = _executed(
        state,
        AddGraphicsTrackEdit(
            track_id="track-stickers",
            name="Stickers",
            objects=(_sticker(),),
        ),
        "1",
    )
    assert state.project.timeline.graphics_tracks[0].graphics_objects[0].kind.value == (
        "animation_sticker"
    )
    state = _executed(
        state,
        SetTrackLockEdit("track-stickers", True),
        "2",
    )
    updated = AnimationStickerObject(
        "sticker-1",
        TimeRange(_time(0), _time(50)),
        GraphicsFade(),
        "animation-1",
        AnimationPlayback(speed=Fraction(2), loop=False, source_start_frame=3),
        Fraction(1, 2),
        Fraction(1, 2),
        Fraction(1, 2),
        Fraction(1, 2),
    )
    rejected = execute(
        state,
        SetGraphicsObjectEdit("track-stickers", updated),
        entry_id="entry-3",
        prepare_id="prepare-3",
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    assert state.project.timeline.get_graphics_object("sticker-1") == _sticker()


def test_referenced_resource_cannot_be_removed() -> None:
    project = _project()
    project.add_animation_resource(_resource())
    state = fresh_state(project, session_id="session")
    state = _executed(
        state,
        AddGraphicsTrackEdit(
            track_id="track-stickers",
            name="Stickers",
            objects=(_sticker(),),
        ),
        "1",
    )
    rejected = execute(
        state,
        RemoveAnimationResourceEdit("animation-1"),
        entry_id="entry-2",
        prepare_id="prepare-2",
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    state = _executed(
        state,
        RemoveGraphicsObjectsEdit("track-stickers", ("sticker-1",)),
        "3",
    )
    state = _executed(state, RemoveAnimationResourceEdit("animation-1"), "4")
    assert state.project.animation_resources == ()
