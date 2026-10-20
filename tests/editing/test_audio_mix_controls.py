"""Persistent audio controls, atomic history and frozen Program parameters."""

from fractions import Fraction
from dataclasses import replace

import pytest

from movix.core import (
    AudioElementMix, Clip, CoreError, Project, ProjectDocumentContext,
    MediaPathFlavor, ProjectFormatError, Time, PROJECT_JSON_SCHEMA,
)
from movix.editing import (
    ProjectEditRequest, ProjectEditStatus, SetAudioElementMixEdit,
    SetTrackAudioLevelEdit,
)
from movix.program import compile_program_execution_window
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import _audio_only_project
from tests.program.test_program_execution_window import _program


def _operations() -> tuple[
    SetTrackAudioLevelEdit | SetAudioElementMixEdit, ...
]:
    return (
        SetTrackAudioLevelEdit("track-a1", Fraction(-3, 2)),
        SetAudioElementMixEdit(
            "clip-a1", "clip-a1-element",
            AudioElementMix(Fraction(6), (1, 0)),
        ),
    )


def test_mix_atomic_history_noop_stale_undo_and_roundtrip() -> None:
    _, session = stage_session(project=_audio_only_project())
    before = session.observe()
    request = ProjectEditRequest(
        before.editing.version, _operations(), "Audio mix",
    )
    result = session.editing.execute(request)
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == before.state.project_revision + 1
    stale = session.editing.execute(request)
    assert stale.status is not ProjectEditStatus.COMMITTED
    assert session.editing.execute(ProjectEditRequest(
        after.editing.version, _operations(), "Same audio mix",
    )).status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == 1
    project = session.observe().project
    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/edit/project.movix",
    )
    saved = project.to_dict(target_context=context)
    assert saved["schema"] == PROJECT_JSON_SCHEMA
    reopened = Project.from_dict(saved, source_context=context)
    track = reopened.timeline.get_track("track-a1")
    assert track.audio_level_db == Fraction(-3, 2)
    assert reopened.timeline.get_clip("clip-a1").element(
        "clip-a1-element",
    ).mix == AudioElementMix(Fraction(6), (1, 0))
    session.editing.undo(expected=session.observe().editing.version)
    track = session.observe().project.timeline.get_track("track-a1")
    assert track.audio_level_db == 0
    session.editing.redo(expected=session.observe().editing.version)
    track = session.observe().project.timeline.get_track("track-a1")
    assert track.audio_level_db == Fraction(-3, 2)


def test_invalid_second_target_rolls_back_entire_mix_batch() -> None:
    _, session = stage_session(project=_audio_only_project())
    before = session.observe()
    result = session.editing.execute(ProjectEditRequest(
        before.editing.version,
        (SetTrackAudioLevelEdit("track-a1", Fraction(9)),
         SetAudioElementMixEdit("clip-a1", "absent", AudioElementMix())),
        "Invalid mix",
    ))
    assert result.status is not ProjectEditStatus.COMMITTED
    assert session.observe().editing == before.editing
    assert session.observe().state == before.state


def test_locked_track_rejects_audio_batch_without_history_or_revision() -> None:
    project = _audio_only_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_locked("track-a1", True)
    _, session = stage_session(project=project)
    before = session.observe()
    result = session.editing.execute(ProjectEditRequest(
        before.editing.version, _operations(), "Locked mix",
    ))
    assert result.status is not ProjectEditStatus.COMMITTED
    assert session.observe().editing == before.editing
    assert session.observe().state == before.state


def test_split_and_detach_preserve_element_mix_and_track_level() -> None:
    project = _audio_only_project()
    editor = project.edit_timeline(project.timeline.id)
    clip = project.timeline.get_clip("clip-a1")
    first = replace(clip.elements[0], mix=AudioElementMix(Fraction(5), (0, 0)))
    second = replace(
        first, id="second-audio", mix=AudioElementMix(Fraction(-2)),
    )
    editor.remove_clip(clip.id)
    editor.insert_clip("track-a1", Clip(
        clip.id, clip.name, clip.timeline_range, (first, second),
        primary_element_id=first.id,
    ))
    editor.set_track_audio_level("track-a1", Fraction(-3))
    left, right = editor.split_clip(
        clip.id, Time.seconds(3), new_clip_id="split-right",
        new_element_ids=("right-first", "right-second"),
    )
    assert tuple(item.mix for item in right.elements) == (first.mix, second.mix)
    editor.detach_clip(
        left.id, new_clip_ids=("detached",), new_track_ids=("detached-track",),
    )
    assert project.timeline.get_track("detached-track").audio_level_db == -3
    mixes = {element.id: element.mix for item in project.timeline.clips
             for element in item.elements}
    assert mixes[first.id] == first.mix
    assert mixes[second.id] == second.mix


def test_program_and_window_freeze_combined_gain_and_element_channels() -> None:
    project = _audio_only_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_audio_element_mix(
        "clip-a1", "clip-a1-element", AudioElementMix(Fraction(6), (0, 0)),
    )
    editor.set_track_audio_level("track-a1", Fraction(-2))
    program = _program(project)
    spans = [item for segment in program.semantics.segments
             for item in segment.audio_contributions]
    assert spans and all(item.level_db == 4 for item in spans)
    assert all(item.channels == (0, 0) for item in spans)
    window = compile_program_execution_window(program)
    assert window.audio[-1].contributions[0].level_db == 4
    editor.set_track_audio_level("track-a1", Fraction(12))
    assert window.audio[-1].contributions[0].level_db == 4


@pytest.mark.parametrize("value", [Fraction(-61), Fraction(25), 0, 0.5])
def test_invalid_levels_are_rejected(value: object) -> None:
    with pytest.raises(CoreError):
        AudioElementMix(value)


@pytest.mark.parametrize(
    "channels", [(True, 0), (-1, 0), (0,), [0, 1], (64, 0)],
)
def test_invalid_channel_intent_is_rejected(channels: object) -> None:
    with pytest.raises(CoreError):
        AudioElementMix(channels=channels)


def test_audio_codec_is_closed_and_previous_schema_is_rejected() -> None:
    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/edit/project.movix",
    )
    project = _audio_only_project()
    document = project.to_dict(target_context=context)
    document["schema"] = "movix.project.v0.6"
    with pytest.raises(ProjectFormatError):
        Project.from_dict(document, source_context=context)
    document["schema"] = PROJECT_JSON_SCHEMA
    mix = document["timeline"]["tracks"][0]["items"][0]["elements"][0]["mix"]
    mix["unknown"] = 1
    with pytest.raises(ProjectFormatError):
        Project.from_dict(document, source_context=context)
