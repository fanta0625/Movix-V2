"""Persistent overlay ranges, edit rebasing and shared Program semantics."""

from dataclasses import replace

import pytest

from movix.core import (
    CoreError, Time, TimeRange, transition_program_range,
    transition_required_handles,
)
from movix.core._clip_codec import clip_document, parse_clip
from movix.core._clip_edit import split_clip, trim_clip_start, ripple_head_trim
from movix.core._timeline_codec import transition_document, _parse_transition
from tests.core.test_clip_effects import _blur, _clip
from tests.core.test_timeline_transitions import _cross
from tests.app.test_transition_inspection import _cut_project
from tests.program.test_program_effects import _evaluate, _project


def test_effect_range_round_trip_and_half_open_activity():
    effect = replace(_blur(), active_range=TimeRange(Time.seconds(1), Time.seconds(1)))
    clip = _clip(effect)
    assert parse_clip(clip_document(clip), "clip").effects == (effect,)
    assert not effect.active_at(Time.zero())
    assert effect.active_at(Time.seconds(1))
    assert not effect.active_at(Time.seconds(2))
    assert not replace(effect, enabled=False).active_at(Time.seconds(1))


def test_effect_interval_splits_program_and_execution_spans():
    from movix.program.execution_window import compile_program_execution_window

    effect = replace(_blur(), active_range=TimeRange(Time(12, 25), Time.seconds(1)))
    project = _project((effect,))
    result = _evaluate(project)
    segments = result.semantics.segments
    assert len(segments) == 3
    assert [bool(item.video_layers[0].effects) for item in segments] == [False, True, False]
    assert [item.timeline_range.start for item in segments] == [Time.zero(), Time(12, 25), Time(37, 25)]
    window = compile_program_execution_window(result)
    assert [
        bool(window.video_samples_at(at)[0].video.effects)
        for at in (Time.zero(), Time(12, 25), Time(37, 25))
    ] == [False, True, False]


def test_effect_range_rejects_an_untyped_value() -> None:
    with pytest.raises(CoreError):
        replace(_blur(), active_range="invalid")


def test_split_rebases_effect_range_without_restarting_it():
    effect = replace(_blur(), active_range=TimeRange(Time(1, 2), Time.seconds(1)))
    clip = _clip(effect)
    left, right = split_clip(clip, Time.seconds(1), new_clip_id="right", new_element_ids=("right-video",))
    assert left.effects[0].active_range == effect.active_range
    assert right.effects[0].active_range == TimeRange(Time(-1, 2), Time.seconds(1))
    assert right.effects[0].active_at(Time.zero())
    assert not right.effects[0].active_at(Time(1, 2))


@pytest.mark.parametrize("ripple", [False, True])
def test_head_trim_rebases_effects_and_restoration_keeps_interval(ripple):
    effect = replace(_blur(), active_range=TimeRange(Time(1, 2), Time.seconds(1)))
    clip = _clip(effect)
    trimmed = ripple_head_trim(clip, Time(1, 2)) if ripple else trim_clip_start(clip, Time(1, 2))
    assert trimmed.effects[0].active_range == TimeRange(Time.zero(), Time.seconds(1))
    restored = ripple_head_trim(trimmed, Time(-1, 2)) if ripple else trim_clip_start(trimmed, Time.zero())
    assert restored.effects == clip.effects


@pytest.mark.parametrize("offset", [-3, 0, 2])
def test_transition_offset_preserves_binding_and_exact_handle_algebra(offset):
    project = _cut_project()
    base = _cross(project, duration=5)
    moved = replace(base, offset_frames=offset)
    assert transition_required_handles(moved) == (3 + offset, 2 - offset)
    rate = project.sequence.program_settings.edit_rate
    assert transition_program_range(project, moved).start == transition_program_range(project, base).start + Time.frames(offset, rate)
    assert _parse_transition(transition_document(moved), "transition") == moved


def test_transition_cannot_slide_off_its_cut():
    transition = _cross(_cut_project(), duration=5)
    with pytest.raises(CoreError):
        replace(transition, offset_frames=3)
    with pytest.raises(CoreError):
        replace(transition, offset_frames=-4)
